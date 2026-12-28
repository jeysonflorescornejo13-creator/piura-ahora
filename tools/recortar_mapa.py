"""Recorta la cartografía pública archivada para el prototipo."""
import gzip
import json
from pathlib import Path

from shapefile import Reader
from shapely import box, make_valid, set_precision
from shapely.geometry import mapping, shape

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "Datos" / "Fase B"
OUTPUT = ROOT / "Proyecto" / "public" / "mapa-piura.geojson"
DOMAIN = box(-84.0, -8.4, -76.5, -2.5)
PROVINCES = {"Ayabaca", "Huancabamba", "Morropon", "Paita",
             "Piura", "Sechura", "Sullana", "Talara"}


def feature(layer, geometry, name=None):
    properties = {"layer": layer}
    if name:
        properties["name"] = name
    simplified = set_precision(geometry, grid_size=0.00001)
    if simplified.is_empty:
        return None
    return {"type": "Feature", "properties": properties, "geometry": mapping(simplified)}


def natural_earth(filename, layer):
    with Reader(str(DATA / filename), encoding="utf-8") as reader:
        for record in reader.iterShapeRecords(bbox=DOMAIN.bounds):
            geometry = shape(record.shape.__geo_interface__)
            if not geometry.is_valid:
                geometry = make_valid(geometry)
            clipped = geometry.intersection(DOMAIN).simplify(.0015, preserve_topology=True)
            if clipped.is_empty:
                continue
            if layer in {"land", "lake"} and clipped.area < .00003:
                continue
            if layer == "river" and clipped.length < .025:
                continue
            yield feature(layer, clipped, record.record.as_dict().get("name"))


def provinces():
    source = DATA / "PER-ADM2-simplified.geojson"
    records = json.loads(source.read_text(encoding="utf-8"))["features"]
    selected = [item for item in records if item["properties"]["shapeName"] in PROVINCES]
    if len(selected) != len(PROVINCES) or {
        item["properties"]["shapeName"] for item in selected
    } != PROVINCES:
        raise ValueError("Se requieren las ocho provincias de Piura exactamente una vez")
    for item in selected:
        name = item["properties"]["shapeName"]
        geometry = shape(item["geometry"])
        if not geometry.is_valid or not DOMAIN.covers(geometry):
            raise ValueError(f"Provincia fuera del dominio o inválida: {name}")
        yield feature("province", geometry, {"Morropon": "Morropón"}.get(name, name))


if __name__ == "__main__":
    features = [
        *natural_earth("ne_10m_land.zip", "land"),
        *provinces(),
        *natural_earth("ne_10m_lakes.zip", "lake"),
        *natural_earth("ne_10m_rivers_lake_centerlines.zip", "river"),
    ]
    rendered = json.dumps(
        {"type": "FeatureCollection", "features": [item for item in features if item]},
        ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")
    OUTPUT.write_bytes(rendered)
    print(f"{len(rendered)} bytes; gzip: {len(gzip.compress(rendered, mtime=0))} bytes")
