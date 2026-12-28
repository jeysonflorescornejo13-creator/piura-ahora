"""Comprobaciones locales de los rásteres GOES y del manifiesto publicado."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import zlib

import numpy as np
from netCDF4 import Dataset
from pyproj import CRS, Geod

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parent
sys.path.insert(0, str(PROJECT / "tools"))

from raster_goes import WGS, WEB, color_indices, grid, transform, web_bounds
from goes_source import Scene, digest, newest_per_slot

RECORDS = ROOT / "Pruebas/Fase C"


def inverse_abi(x, y, cf):
    a, b = cf["semi_major_axis"], cf["semi_minor_axis"]
    height = cf["perspective_point_height"]
    h = height + a
    x, y = x / height, y / height
    a_var = np.sin(x) ** 2 + np.cos(x) ** 2 * (np.cos(y) ** 2 + (a / b) ** 2 * np.sin(y) ** 2)
    b_var = -2 * h * np.cos(x) * np.cos(y)
    c_var = h ** 2 - a ** 2
    radius = (-b_var - np.sqrt(b_var ** 2 - 4 * a_var * c_var)) / (2 * a_var)
    sx = radius * np.cos(x) * np.cos(y)
    sy = -radius * np.sin(x)
    sz = radius * np.cos(x) * np.sin(y)
    return (cf["longitude_of_projection_origin"] - np.degrees(np.arctan2(sy, h - sx)),
            np.degrees(np.arctan((a / b) ** 2 * sz / np.hypot(h - sx, sy))))


def png_check(image):
    if image[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Firma PNG")
    offset = 8
    blocks = {}
    while offset < len(image):
        size, kind = struct.unpack_from("!I4s", image, offset)
        data = image[offset + 8:offset + 8 + size]
        actual, = struct.unpack_from("!I", image, offset + 8 + size)
        if zlib.crc32(kind + data) != actual:
            raise ValueError("CRC PNG")
        blocks[kind] = data
        offset += 12 + size
    if blocks[b"tRNS"][0] != 0:
        raise ValueError("La clase sin datos no es transparente")
    width, height = struct.unpack_from("!2I", blocks[b"IHDR"])
    raw = np.frombuffer(zlib.decompress(blocks[b"IDAT"]), dtype=np.uint8).reshape(height, width + 1)
    assert np.all(raw[:, 0] == 0) and np.max(raw) <= 6
    return width, height, int(np.count_nonzero(raw))


def verify_projection(path, cf):
    native = CRS.from_cf(cf)
    with Dataset(path) as source:
        coords = []
        for axis in ("x", "y"):
            var = source[axis]
            height = cf["perspective_point_height"]
            origin = float(var[0]) * height
            coords.append(origin + float(var.scale_factor) * height * np.arange(var.size))
    x, y = coords
    ix, iy = grid(native, x, y)
    geo = json.loads((ROOT / "Pruebas/Fase A geografía IDEP.json").read_text(encoding="utf-8-sig"))
    points = [(row["attributes"]["Nombre"], row["geometry"]["x"], row["geometry"]["y"])
              for row in geo["provinciales"]]
    base = json.loads((PROJECT / "public/mapa-piura.geojson").read_text(encoding="utf-8"))
    coast = []
    for feature in base["features"]:
        if feature["properties"]["layer"] != "land":
            continue
        shape = feature["geometry"]
        polygons = [shape["coordinates"]] if shape["type"] == "Polygon" else shape["coordinates"]
        for poly in polygons:
            coast.extend((lon, lat) for lon, lat in poly[0]
                         if -81.4 < lon < -80.85 and -6.2 < lat < -4.15)
    for index, latitude in enumerate((-4.6, -5.1, -5.7), start=1):
        lon, lat = min(coast, key=lambda point: abs(point[1] - latitude))
        points.append((f"Costa Natural Earth {index}", lon, lat))

    west, _, _, north = web_bounds()
    distances = {}
    for name, lon, lat in points:
        px, py = transform(WGS, WEB).transform(lon, lat)
        col, row = int((px - west) // 2000), int((north - py) // 2000)
        assert 0 <= row < iy.shape[0] and 0 <= col < ix.shape[1]
        sample_lon, sample_lat = inverse_abi(x[ix[row, col]], y[iy[row, col]], cf)
        center_lon, center_lat = transform(WEB, WGS).transform(west + (col + .5) * 2000, north - (row + .5) * 2000)
        meters = Geod(ellps="WGS84").inv(center_lon, center_lat, sample_lon, sample_lat)[2]
        assert meters <= 1_500, (name, meters)
        distances[name] = round(meters, 1)
    return distances


def main():
    path = PROJECT / ".observaciones"
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    report = json.loads((RECORDS / "Transferencia.json").read_text(encoding="utf-8"))
    by_name = {Path(row["key"]).stem: ROOT / row["path"] for row in report["scenes"]}
    frames = manifest["observations"]
    assert len(frames) == 13
    assert manifest["latest_obs_id"] == frames[-1]["id"]
    starts = [datetime.fromisoformat(frame["scan_start_at"]) for frame in frames]
    intervals = [(b - a).total_seconds() for a, b in zip(starts, starts[1:])]
    assert intervals == [600] * 12
    for frame in frames:
        binary = (path / frame["asset_url"]).read_bytes()
        assert len(binary) == frame["size"]["bytes"] and sha256(binary).hexdigest() == frame["checksum"]
        assert digest(by_name[frame["id"]]) == frame["source_sha256"]
        width, height, valid = png_check(binary)
        assert (width, height) == (frame["size"]["width"], frame["size"]["height"])
        assert valid == frame["quality_flags"]["valid_pixels"]
    indices = color_indices(np.array([[np.nan, 190, 230, 250, 273.15, 310]]))
    assert indices.tolist() == [[0, 1, 2, 3, 5, 6]]
    malformed = bytearray(binary)
    malformed[-1] ^= 1
    try:
        png_check(malformed)
    except ValueError:
        pass
    else:
        raise AssertionError("PNG con CRC dañado aceptado")
    sample = report["scenes"][-1]
    scene = Scene(sample["key"], sample["bytes"], None)
    assert newest_per_slot([scene, scene]) == [scene]
    distances = verify_projection(by_name[frames[-1]["id"]], frames[-1]["native_crs"])
    summary = {
        "frames": len(frames), "intervals_sec": intervals, "dimensions": [width, height],
        "png_total_bytes": sum(frame["size"]["bytes"] for frame in frames),
        "nearest_sample_to_output_center_m": distances,
        "first_observed": frames[0]["observed_at"], "last_observed": frames[-1]["observed_at"],
        "s3_after_scan_end_sec": [
            round((datetime.fromisoformat(frame["available_at"]) -
                   datetime.fromisoformat(frame["scan_end_at"])).total_seconds(), 1)
            for frame in frames
        ],
    }
    (RECORDS / "Raster.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=True))


if __name__ == "__main__":
    main()
