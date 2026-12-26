"""Produce el mismo ráster del visor a partir de rangos verificados de GOES‑19."""
from hashlib import sha256
import json

import h5py
import numpy as np

from goes_ranges import S3Ranges, decode_region
from goes_source import now, stamp
from raster_goes import STEP_M, WEB, WGS, png, transform, web_bounds


def crop_payload(scene, budget):
    with S3Ranges(scene, budget) as remote:
        with h5py.File(remote, "r", driver="fileobj") as source:
            kelvin, midpoint, cf, flags, step = decode_region(source, scene)
        fetched = stamp(now())
        receipt = {
            "method": "https_ranges",
            "etag": remote.etag,
            "receipt_sha256": sha256(json.dumps(sorted(remote.receipts), separators=(",", ":")).encode()).hexdigest(),
            "charged_bytes": remote.bytes_charged,
        }
    valid = np.isfinite(kelvin)
    if not valid.any():
        raise ValueError("Sin píxeles válidos en el dominio")
    quality = {
        "acceptable_dqf": 0, "valid_pixels": int(valid.sum()), "total_pixels": int(valid.size),
        "native_window": list(flags.shape), "native_shape": [5424, 5424], "native_step_m": round(step, 3),
        "native_dqf": {str(flag): int(count) for flag, count in zip(*np.unique(flags, return_counts=True))},
        "min_k": round(float(kelvin[valid].min()), 2), "max_k": round(float(kelvin[valid].max()), 2),
    }
    pixels = png(kelvin)
    checksum = sha256(pixels).hexdigest()
    start, end, created = scene.timing
    limits = web_bounds()
    geographic = transform(WEB, WGS).transform_bounds(*limits)
    return {
        "id": scene.name[:-3], "source_id": "goes19-abi-c13", "kind": "SAT_OBS",
        "observed_at": stamp(midpoint), "scan_start_at": stamp(start), "scan_end_at": stamp(end),
        "created_at": stamp(created), "available_at": stamp(scene.available_at) if scene.available_at else None,
        "first_seen_at": stamp(scene.first_seen_at) if scene.first_seen_at else None,
        "fetched_at": fetched, "validity": "valid" if valid.all() else "partial",
        "units": "K", "coverage": "Piura + halo regional provisional",
        "raster_bounds": [round(value, 8) for value in geographic], "projected_bounds": list(limits),
        "native_crs": cf, "rendered_crs": "EPSG:3857", "spatial_resolution": {"web_grid_m": STEP_M},
        "size": {"width": int(kelvin.shape[1]), "height": int(kelvin.shape[0]), "bytes": len(pixels)},
        "quality_flags": quality, "source_url": scene.url, "source_bytes": scene.bytes,
        "source_sha256": None, "acquisition": receipt, "checksum": checksum,
        "asset_url": f"frames/{checksum}.png", "issued_at": None, "valid_at": None,
        "horizon_min": None, "algorithm_version": "ir-c13-v1",
    }, pixels
