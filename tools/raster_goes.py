"""Decodificación CMI y reproyección por vecino más cercano, con máscara DQF."""
from datetime import datetime
from hashlib import sha256
import math
from pathlib import Path
import struct
import zlib

from netCDF4 import Dataset, num2date
import numpy as np
from pyproj import CRS, Transformer

from goes_source import digest, stamp

DEPARTMENT = (-81.327, -6.371, -79.208, -4.080)
HALO_M = 115_000
STEP_M = 2_000
MOTION_HALO_M = 58 * STEP_M
WGS = CRS.from_epsg(4326)
UTM = CRS.from_epsg(32717)
WEB = CRS.from_epsg(3857)
IR_BREAKS_C = (-60, -40, -20, 0, 20)
PALETTE = (
    (0, 0, 0, 0), (63, 48, 123, 245), (105, 89, 167, 239),
    (141, 155, 198, 219), (173, 190, 211, 169),
    (209, 223, 231, 120), (231, 236, 227, 45),
)


def transform(source, target):
    return Transformer.from_crs(source, target, always_xy=True)


def regional_utm_bounds(halo_m=MOTION_HALO_M):
    """Límites regionales redondeados a la rejilla UTM común de 2 km."""
    projected = transform(WGS, UTM).transform_bounds(*DEPARTMENT, densify_pts=101)
    core = tuple(
        int(round_out(point / STEP_M) * STEP_M)
        for point, round_out in zip(projected, (math.floor, math.floor, math.ceil, math.ceil))
    )
    west, south, east, north = core
    return core, (west - halo_m, south - halo_m, east + halo_m, north + halo_m)


def web_bounds():
    a, b, c, d = transform(WGS, UTM).transform_bounds(*DEPARTMENT, densify_pts=101)
    limits = transform(UTM, WEB).transform_bounds(
        a - HALO_M, b - HALO_M, c + HALO_M, d + HALO_M, densify_pts=101
    )
    return tuple(
        int(round_out(value / STEP_M) * STEP_M)
        for value, round_out in zip(limits, (math.floor, math.floor, math.ceil, math.ceil))
    )


def grid(native, x, y, projected_bounds=None, grid_crs=WEB):
    west, south, east, north = projected_bounds or web_bounds()
    tx, ty = np.meshgrid(
        np.arange(west + STEP_M / 2, east, STEP_M),
        np.arange(north - STEP_M / 2, south, -STEP_M),
    )
    gx, gy = transform(grid_crs, native).transform(tx, ty, errcheck=True)
    if not (x[0] <= gx.min() <= gx.max() <= x[-1] and y[-1] <= gy.min() <= gy.max() <= y[0]):
        raise ValueError("El dominio no cabe en la rejilla de origen")
    ix = np.rint((gx - x[0]) / (x[1] - x[0])).astype(np.int32)
    iy = np.rint((gy - y[0]) / (y[1] - y[0])).astype(np.int32)
    return ix, iy


def read_scene(path, item, *, projected_bounds=None, grid_crs=WEB):
    with Dataset(path) as scene:
        start, end, created = item.timing
        for field, value in (
            ("time_coverage_start", start), ("time_coverage_end", end), ("date_created", created)
        ):
            if datetime.fromisoformat(scene.getncattr(field)) != value:
                raise ValueError(f"{field} difiere del nombre de objeto")
        cmi, dqf = scene["CMI"], scene["DQF"]
        if (
            scene.platform_ID != "G19" or int(scene["band_id"][0]) != 13
            or cmi.units != "K" or cmi.dimensions != ("y", "x") or dqf.dimensions != cmi.dimensions
            or scene["x"].units != "rad" or scene["y"].units != "rad"
            or dqf.flag_meanings.split()[0] != "good_pixel_qf"
        ):
            raise ValueError("Producto, unidades o DQF incompatibles")
        time = scene["t"]
        midpoint = num2date(time[...].item(), time.units, only_use_cftime_datetimes=False)
        midpoint = midpoint.replace(tzinfo=start.tzinfo)
        if abs((midpoint - (start + (end - start) / 2)).total_seconds()) > .1:
            raise ValueError("Punto medio de captura incoherente")
        projection = scene[cmi.grid_mapping]
        cf = {key: projection.getncattr(key) for key in projection.ncattrs()}
        native = CRS.from_cf(cf)
        height = float(cf["perspective_point_height"])
        x = np.asarray(scene["x"][:], dtype=np.float64) * height
        y = np.asarray(scene["y"][:], dtype=np.float64) * height
        # Reconstituir la rejilla con los pasos CF, sin acumular error de coma flotante.
        for axis, coord, sign in (("x", x, 1), ("y", y, -1)):
            spacing = float(scene[axis].scale_factor) * height
            if coord.size < 2 or sign * spacing <= 0 or not np.allclose(
                np.diff(coord), spacing, rtol=.003
            ):
                raise ValueError("Rejilla ABI no uniforme")
            coord[:] = coord[0] + spacing * np.arange(len(coord))
        ix, iy = grid(native, x, y, projected_bounds, grid_crs)
        left, top = int(ix.min()), int(iy.min())
        window = np.s_[top:int(iy.max()) + 1, left:int(ix.max()) + 1]
        subset = cmi[window]
        flags = dqf[window]
        if subset.shape != flags.shape:
            raise ValueError("CMI y DQF no coinciden en la ventana")
        window_counts = np.unique(flags.astype(np.int16).filled(-1), return_counts=True)
        nearest = (iy - top, ix - left)
        kelvin = subset[nearest]
        sampled_flags = flags[nearest].astype(np.int16).filled(-1)
        valid = (
            ~np.ma.getmaskarray(kelvin) & (sampled_flags == 0)
            & np.isfinite(kelvin.data) & (kelvin.data > 0)
        )
        if not np.any(valid):
            raise ValueError("Sin píxeles válidos en el dominio")
        output = np.full(kelvin.shape, np.nan, dtype=np.float32)
        output[valid] = kelvin.data[valid]
        return output, midpoint, cf, {
            "acceptable_dqf": 0, "valid_pixels": int(valid.sum()),
            "total_pixels": int(valid.size), "native_window": list(subset.shape),
            "native_shape": list(cmi.shape), "native_step_m": round(float(x[1] - x[0]), 3),
            "native_dqf": {str(flag): int(count) for flag, count in zip(*window_counts)},
            "min_k": round(float(np.min(output[valid])), 2),
            "max_k": round(float(np.max(output[valid])), 2),
        }


def chunk(kind, data):
    return struct.pack("!I", len(data)) + kind + data + struct.pack("!I", zlib.crc32(kind + data))


def color_indices(kelvin):
    indices = np.zeros(kelvin.shape, dtype=np.uint8)
    mask = np.isfinite(kelvin)
    indices[mask] = np.digitize(kelvin[mask] - 273.15, IR_BREAKS_C) + 1
    return indices


def png(kelvin):
    pixels = color_indices(kelvin)
    height, width = pixels.shape
    scanlines = np.pad(pixels, ((0, 0), (1, 0))).tobytes()
    return b"\x89PNG\r\n\x1a\n" + b"".join((
        chunk(b"IHDR", struct.pack("!2I5B", width, height, 8, 3, 0, 0, 0)),
        chunk(b"PLTE", bytes(value for rgba in PALETTE for value in rgba[:3])),
        chunk(b"tRNS", bytes(rgba[3] for rgba in PALETTE)),
        chunk(b"IDAT", zlib.compress(scanlines, level=7)),
        chunk(b"IEND", b""),
    ))


def frame_payload(path: Path, scene, fetched_at):
    kelvin, midpoint, cf, quality = read_scene(path, scene)
    pixels = png(kelvin)
    sha = sha256(pixels).hexdigest()
    start, end, created = scene.timing
    west, south, east, north = web_bounds()
    lon1, lat1, lon2, lat2 = transform(WEB, WGS).transform_bounds(west, south, east, north)
    return {
        "id": scene.name[:-3], "source_id": "goes19-abi-c13", "kind": "SAT_OBS",
        "observed_at": stamp(midpoint), "scan_start_at": stamp(start), "scan_end_at": stamp(end),
        "created_at": stamp(created), "available_at": stamp(scene.available_at) if scene.available_at else None,
        "first_seen_at": stamp(scene.first_seen_at) if scene.first_seen_at else None,
        "fetched_at": fetched_at, "validity": "valid" if quality["valid_pixels"] == quality["total_pixels"] else "partial",
        "units": "K", "coverage": "Piura + halo regional provisional",
        "raster_bounds": [round(value, 8) for value in (lon1, lat1, lon2, lat2)],
        "projected_bounds": [west, south, east, north],
        "native_crs": {key: value for key, value in cf.items()},
        "rendered_crs": "EPSG:3857", "spatial_resolution": {"web_grid_m": STEP_M},
        "size": {"width": int(kelvin.shape[1]), "height": int(kelvin.shape[0]), "bytes": len(pixels)},
        "quality_flags": quality,
        "source_url": scene.url, "source_bytes": path.stat().st_size, "source_sha256": digest(path),
        "checksum": sha, "asset_url": f"frames/{sha}.png",
        "issued_at": None, "valid_at": None, "horizon_min": None, "algorithm_version": "ir-c13-v1",
    }, pixels
