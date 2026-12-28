"""Produce el mismo ráster del visor a partir de rangos verificados de GOES‑19."""
from hashlib import sha256
import io
import json
from pathlib import Path

import h5py
import numpy as np

from goes_ranges import S3Ranges, decode_region
from goes_source import now, stamp
from raster_goes import MOTION_HALO_M, STEP_M, UTM, WEB, WGS, png, regional_utm_bounds, transform, web_bounds

MOTION_INPUTS = Path(__file__).resolve().parents[1] / ".estimaciones/inputs"


def crop_payload(scene, budget):
    with S3Ranges(scene, budget) as remote:
        with h5py.File(remote, "r", driver="fileobj") as source:
            kelvin, midpoint, cf, flags, step = decode_region(source, scene)
            _, work_bounds = regional_utm_bounds(MOTION_HALO_M)
            motion_kelvin, motion_midpoint, _, _, _ = decode_region(
                source, scene, projected_bounds=work_bounds, grid_crs=UTM
            )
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
    # Guardar el recorte calibrado, no la escena completa. El modelo usa una
    # rejilla UTM de 2 km con el mismo halo definido en motion_core.
    motion_buffer = io.BytesIO()
    np.savez_compressed(motion_buffer, kelvin=motion_kelvin.astype(np.float32, copy=False))
    motion_data = motion_buffer.getvalue()
    motion_sha = sha256(motion_data).hexdigest()
    MOTION_INPUTS.mkdir(parents=True, exist_ok=True)
    motion_path = MOTION_INPUTS / f"{scene.name[:-3]}.npz"
    motion_path.write_bytes(motion_data)
    input_manifest = MOTION_INPUTS / "manifest.json"
    try:
        inputs = json.loads(input_manifest.read_text(encoding="utf-8"))
        if not isinstance(inputs, list):
            inputs = []
    except (OSError, ValueError):
        inputs = []
    entry = {"id": scene.name[:-3], "observed_at": stamp(motion_midpoint),
             "scan_end_at": stamp(scene.timing[1]), "available_at": stamp(scene.available_at) if scene.available_at else None,
             "fetched_at": fetched, "asset_url": motion_path.name, "sha256": motion_sha}
    inputs = [row for row in inputs if isinstance(row, dict) and row.get("id") != entry["id"]]
    inputs.append(entry)
    inputs.sort(key=lambda row: row["observed_at"])
    inputs = inputs[-6:]
    for old in MOTION_INPUTS.glob("*.npz"):
        if old.name not in {row["asset_url"] for row in inputs}:
            old.unlink(missing_ok=True)
    input_manifest.write_text(json.dumps(inputs, ensure_ascii=False, indent=2), encoding="utf-8")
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
