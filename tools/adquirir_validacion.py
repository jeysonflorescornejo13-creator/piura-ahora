"""Adquiere solo rangos S3 para la rejilla UTM congelada del conjunto E."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timedelta
from hashlib import sha256
import http.client
import json
from pathlib import Path

import h5py
import numpy as np

from actualizar_goes import ROOT, atomic_write
from goes_source import Scene, catalog, stamp
from motion_core import bounds
from goes_ranges import MAX_FILE_TRANSFER, S3Ranges, decode_region as decode_crop
from raster_goes import UTM, read_scene

PROJECT = ROOT / "Proyecto"
PROTOCOL = PROJECT / "protocolo-e.json"
OUTPUT = ROOT / "Datos/Fase E"
EVIDENCE = ROOT / "Pruebas/Fase E"


def read_protocol():
    raw = PROTOCOL.read_bytes()
    config = json.loads(raw)
    for name, expected in config["frozen_sha256"].items():
        if sha256((PROJECT / "tools" / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Motor congelado distinto: {name}")
    return config, sha256(raw).hexdigest()


def decode_region(source, scene):
    kelvin, observed, _, _, _ = decode_crop(source, scene, bounds()[1], UTM)
    return kelvin, observed


def scene_dict(scene):
    return {"key": scene.key, "bytes": scene.bytes, "available_at": stamp(scene.available_at)}


def scene_from(row):
    return Scene(row["key"], row["bytes"], datetime.fromisoformat(row["available_at"]))


def prepare_catalog(config, frozen_hash):
    selected = {}
    events = []
    xml_bytes = 0
    for event in config["events"]:
        anchor = datetime.fromisoformat(event["anchor"])
        items, count = catalog(anchor + timedelta(hours=1))
        xml_bytes += count
        pool = {int(item.timing[0].timestamp()) // 600: item for item in items}
        slot = int(anchor.timestamp()) // 600
        keys = {}
        for offset in [-20, -10, 0, *config["horizons_min"]]:
            item = pool.get(slot + offset // 10)
            keys[str(offset)] = item.key if item else None
            if item is not None:
                selected[item.key] = scene_dict(item)
        events.append({**event, "keys_by_offset": keys})
    return {"protocol_sha256": frozen_hash, "events": events, "objects": list(selected.values()),
            "xml_bytes": xml_bytes}


def acquire(scene):
    folder = OUTPUT / "recortes"
    binary = folder / (scene.name[:-3] + ".npz")
    receipt = folder / (scene.name[:-3] + ".json")
    if binary.is_file() and receipt.is_file():
        metadata = json.loads(receipt.read_text(encoding="utf-8"))
        if metadata["key"] == scene.key and sha256(binary.read_bytes()).hexdigest() == metadata["subset_sha256"]:
            return {"key": scene.key, "status": "ok", "cached": True, "charged": 0}
        raise ValueError("Caché de recorte inconsistente")
    with S3Ranges(scene) as remote:
        try:
            with h5py.File(remote, "r", driver="fileobj") as source:
                kelvin, observed = decode_region(source, scene)
            buffer = io.BytesIO()
            np.savez_compressed(buffer, kelvin=kelvin)
            payload = buffer.getvalue()
            metadata = {
                **scene_dict(scene), "observed_at": stamp(observed),
                "scan_end_at": stamp(scene.timing[1]), "subset_sha256": sha256(payload).hexdigest(),
                "grid": "EPSG:32717", "bounds": bounds()[1], "spacing_m": 2000,
                "etag": remote.etag, "ranges": remote.receipts, "bytes_charged": remote.bytes_charged,
            }
            atomic_write(binary, payload)
            atomic_write(receipt, json.dumps(metadata, ensure_ascii=True, indent=2).encode())
            return {"key": scene.key, "status": "ok", "cached": False, "charged": remote.bytes_charged}
        except (ValueError, OSError, KeyError, RuntimeError, http.client.HTTPException) as error:
            return {"key": scene.key, "status": "failed", "charged": remote.bytes_charged, "error": str(error)}


def equivalence():
    report = json.loads((ROOT / "Pruebas/Fase C/Transferencia.json").read_text(encoding="utf-8"))
    row = report["scenes"][-1]
    scene = scene_from(row)
    local = ROOT / row["path"]
    reference, t, _, _ = read_scene(local, scene, projected_bounds=bounds()[1], grid_crs=UTM)
    with h5py.File(local, "r") as source:
        hdf, hdf_time = decode_region(source, scene)
    if t != hdf_time or not np.array_equal(reference, hdf, equal_nan=True):
        raise RuntimeError("El lector HDF local difiere del NetCDF congelado")
    with S3Ranges(scene) as remote:
        with h5py.File(remote, "r", driver="fileobj") as source:
            online, online_time = decode_region(source, scene)
        if online_time != t or not np.array_equal(online, reference, equal_nan=True):
            raise RuntimeError("El recorte por rangos difiere de la escena NOAA conservada")
        return {**scene_dict(scene), "bits_identical": True, "etag": remote.etag,
                "bytes_charged": remote.bytes_charged, "ranges": remote.receipts}


def main():
    import cv2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-only", action="store_true")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    config, frozen = read_protocol()
    plan_file = EVIDENCE / "Catalogo.json"
    if plan_file.is_file():
        plan = json.loads(plan_file.read_text(encoding="utf-8"))
        if plan["protocol_sha256"] != frozen:
            raise ValueError("Catálogo pertenece a otro protocolo")
    else:
        plan = prepare_catalog(config, frozen)
        atomic_write(plan_file, json.dumps(plan, indent=2).encode())
    if (1 + len(plan["objects"])) * MAX_FILE_TRANSFER + plan["xml_bytes"] > 242_000_000:
        raise ValueError("La selección supera la reserva local para los datos satelitales")
    print(f"{len(plan['objects'])} claves de diez ventanas, {plan['xml_bytes']} bytes XML", flush=True)
    if args.catalog_only:
        return
    log = EVIDENCE / "Descargas.jsonl"
    if log.exists():
        raise RuntimeError("Adquisición ya iniciada. Revisar el registro antes de un nuevo presupuesto.")
    calibration = equivalence()
    atomic_write(EVIDENCE / "Equivalencia.json", json.dumps(calibration, indent=2).encode())
    with log.open("x", encoding="utf-8") as evidence:
        with ProcessPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(acquire, scene_from(row)): row["key"] for row in plan["objects"]}
            for index, future in enumerate(as_completed(futures), 1):
                row = future.result()
                evidence.write(json.dumps(row, ensure_ascii=True) + "\n")
                evidence.flush()
                if index % 10 == 0 or row["status"] != "ok" or index == len(futures):
                    print(index, "/", len(futures), row["status"], row.get("error", ""), flush=True)


if __name__ == "__main__":
    main()
