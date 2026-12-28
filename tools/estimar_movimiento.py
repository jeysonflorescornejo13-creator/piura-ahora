"""Procesa tres recortes térmicos regionales y escribe estimaciones separadas."""
import argparse
from datetime import datetime, timedelta
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import time

import cv2
import numpy as np

from actualizar_goes import ARCHIVE, CACHE, ROOT, archive_rows, atomic_write, parse_optional, read_json
from goes_source import HOST, Scene, digest, newest_per_slot, now, stamp
from motion_core import (
    COVERAGE_LIMIT, FRESH_SECONDS, HALO_CELLS, HALO_M, HORIZONS, Rejected,
    Input, advect, bounds, configure_cpu, dense_motion, global_motion, persistence, portion,
    translate, validate_inputs,
)
from raster_goes import STEP_M, UTM, WEB, WGS, png, read_scene, transform

VERSION = "ir-farneback-utm17s-v1"
PROJECT = Path(__file__).resolve().parents[1]
TARGET = PROJECT / ".estimaciones"
POLICY_PATH = PROJECT / "REJILLA-MOVIMIENTO.md"
DEFAULT_REPORT = ROOT / "Pruebas/Fase C/Transferencia.json"
AREA = np.s_[HALO_CELLS:-HALO_CELLS, HALO_CELLS:-HALO_CELLS]


def report_from_manifest():
    """Reutiliza recortes UTM verificados que produjo el actualizador regional."""
    manifest = read_json(PROJECT / ".observaciones/manifest.json", {})
    inputs = read_json(TARGET / "inputs/manifest.json", [])
    rows, receipts = [], []
    if manifest.get("schema_version") != 1 or not isinstance(inputs, list):
        return None
    by_id = {row.get("id"): row for row in inputs if isinstance(row, dict)}
    for frame in manifest.get("observations", []):
        if not isinstance(frame, dict):
            continue
        url = frame.get("source_url", "")
        motion = by_id.get(frame.get("id"))
        if (not url.startswith(HOST + "/") or frame.get("fetched_at") is None or not motion
                or motion.get("observed_at") != frame.get("observed_at")
                or motion.get("scan_end_at") != frame.get("scan_end_at")
                or motion.get("fetched_at") != frame.get("fetched_at")
                or motion.get("asset_url") != f"{frame.get('id')}.npz"
                or not isinstance(motion.get("sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", motion["sha256"])):
            continue
        scene = Scene(url[len(HOST) + 1:], frame["source_bytes"], parse_optional(frame["available_at"]))
        path = TARGET / "inputs" / motion.get("asset_url", "")
        checksum = motion.get("sha256")
        if scene.url != url or not path.is_file() or not isinstance(checksum, str) or digest(path) != checksum:
            continue
        rows.append({"key": scene.key, "bytes": scene.bytes,
                     "available_at": frame["available_at"], "first_seen_at": frame["first_seen_at"],
                     "observed_at": motion["observed_at"], "path": str(path)})
        receipts.append({"url": url, "fin": frame["fetched_at"], "sha256": checksum})
    return {"scenes": rows, "downloads": receipts}


def candidates(report, cutoff):
    rows, receipts = archive_rows(report)
    chosen = {}
    for row in rows:
        scene = Scene(row["key"], row["bytes"], parse_optional(row["available_at"]))
        receipt = receipts.get(scene.name)
        fetched = parse_optional(receipt.get("fin")) if receipt else None
        if scene.available_at is not None and fetched is not None and scene.available_at <= fetched <= cutoff:
            chosen[scene.key] = (scene, ROOT / row["path"], fetched, receipt["sha256"],
                                 parse_optional(row.get("observed_at")))
    freshest = newest_per_slot(row[0] for row in chosen.values())[-3:]
    if len(freshest) < 3:
        raise Rejected("No hay tres escenas adquiridas antes del reloj de emisión.")
    start, end, _ = freshest[-1].timing
    midpoint = start + (end - start) / 2
    if not 0 <= (cutoff - midpoint).total_seconds() <= FRESH_SECONDS:
        raise Rejected("La última captura disponible supera 20 min de antigüedad.")
    return [chosen[item.key] for item in freshest]


def web_mapping(core):
    limits = transform(UTM, WEB).transform_bounds(*core, densify_pts=101)
    west = int(np.floor(limits[0] / STEP_M) * STEP_M)
    south = int(np.floor(limits[1] / STEP_M) * STEP_M)
    east = int(np.ceil(limits[2] / STEP_M) * STEP_M)
    north = int(np.ceil(limits[3] / STEP_M) * STEP_M)
    x, y = np.meshgrid(np.arange(west + STEP_M / 2, east, STEP_M),
                       np.arange(north - STEP_M / 2, south, -STEP_M))
    utm_x, utm_y = transform(WEB, UTM).transform(x, y, errcheck=True)
    px = ((utm_x - core[0]) / STEP_M - .5).astype(np.float32)
    py = ((core[3] - utm_y) / STEP_M - .5).astype(np.float32)
    geographic = transform(WEB, WGS).transform_bounds(west, south, east, north)
    return px, py, [round(value, 8) for value in geographic]


def preview_image(core_data, px, py):
    value = cv2.remap(
        core_data, px, py, cv2.INTER_NEAREST,
        borderMode=cv2.BORDER_CONSTANT, borderValue=float("nan"),
    )
    return png(value), value.shape


def evaluate(folder, inventory, clock):
    started = time.perf_counter()
    core, expanded = bounds()
    px, py, geographic = web_mapping(core)
    sources = []
    inputs = []
    for scene, path, fetched, expected_sha, observed_at in candidates(inventory, clock):
        if path.suffix == ".npz":
            if digest(path) != expected_sha:
                raise Rejected("El recorte térmico local no coincide con su SHA-256.")
            with np.load(path, allow_pickle=False) as archive:
                kelvin = archive["kelvin"].astype(np.float32, copy=True)
            expected_shape = ((expanded[3] - expanded[1]) // STEP_M,
                              (expanded[2] - expanded[0]) // STEP_M)
            if kelvin.shape != expected_shape:
                raise Rejected("La rejilla UTM local no coincide con el contrato espacial.")
            observed = observed_at or scene.timing[0] + (scene.timing[1] - scene.timing[0]) / 2
            quality = {"valid_pixels": int(np.isfinite(kelvin).sum()), "total_pixels": int(kelvin.size)}
        else:
            if path.stat().st_size != scene.bytes or digest(path) != expected_sha:
                raise Rejected("La escena local no coincide con su tamaño o SHA-256.")
            kelvin, observed, _, quality = read_scene(path, scene, projected_bounds=expanded, grid_crs=UTM)
        sources.append({
            "id": scene.name[:-3], "observed_at": stamp(observed),
            "scan_end_at": stamp(scene.timing[1]), "available_at": stamp(scene.available_at),
            "fetched_at": stamp(fetched), "source_bytes": scene.bytes,
            "source_sha256": expected_sha if path.suffix != ".npz" else None,
            "input_sha256": expected_sha,
            "input_kind": "regional_utm_kelvin" if path.suffix == ".npz" else "netcdf_scene",
            "core_valid_px": int(np.isfinite(kelvin[AREA]).sum()), "dqf": quality,
        })
        inputs.append(Input(kelvin, observed, scene.timing[1], scene.available_at, fetched))

    cadence = validate_inputs(inputs, clock, AREA)
    motion, valid = dense_motion(inputs, cadence)
    support = portion(valid, AREA)
    base = inputs[-1]
    latest = sources[-1]["id"]
    baseline, correlation = global_motion(inputs[-2].kelvin, base.kelvin, cadence[-1])
    ready = 0
    frames = []
    arrays = {"observed_k": base.kelvin[AREA], "persistence_k": persistence(base.kelvin[AREA]),
              "east_m_s": np.where(valid[AREA], motion[AREA][:, :, 0], np.nan),
              "north_m_s": np.where(valid[AREA], -motion[AREA][:, :, 1], np.nan)}
    valid_speed = np.linalg.norm(motion[AREA], axis=2)[valid[AREA]]
    for horizon, value in advect(base.kelvin, motion, valid):
        valid_at = base.observed + timedelta(minutes=horizon)
        core_data = value[AREA]
        arrays[f"dense_{horizon}_k"] = core_data.copy()
        if baseline is not None:
            arrays[f"translation_{horizon}_k"] = translate(base.kelvin, baseline, horizon * 60)[AREA]
        covered = portion(np.isfinite(core_data), np.s_[:, :])
        frame = {
            "kind": "SAT_CLOUD_ESTIMATE", "base_obs_id": latest, "issued_at": stamp(clock),
            "valid_at": stamp(valid_at), "horizon_min": horizon, "coverage_fraction": round(covered, 6),
            "algorithm_version": VERSION, "units": "K", "raster_bounds": geographic,
            "rendered_crs": "EPSG:3857", "status": "ready",
        }
        if valid_at <= clock:
            frame["status"] = "expired"
        elif covered < COVERAGE_LIMIT:
            frame["status"] = "insufficient_coverage"
        else:
            image, (height, width) = preview_image(core_data, px, py)
            checksum = sha256(image).hexdigest()
            relative = f"frames/{checksum}.png"
            atomic_write(folder / relative, image)
            frame.update({"checksum": checksum, "asset_url": relative,
                          "size": {"bytes": len(image), "width": width, "height": height}})
            ready += 1
        frames.append(frame)

    array_buffer = io.BytesIO()
    np.savez_compressed(array_buffer, **arrays)
    experiment = {"core_bounds_utm": core, "work_bounds_utm": expanded,
                  "grid_shape": list(base.kelvin.shape), "core_shape": list(base.kelvin[AREA].shape),
                  "spacing_m": STEP_M, "interval_s": cadence, "halo_m": HALO_M,
                  "valid_velocity_fraction": round(support, 6), "ready": ready,
                  "speed_m_s": None if not valid_speed.size else {
                      "median": round(float(np.median(valid_speed)), 3),
                      "max": round(float(valid_speed.max()), 3),
                  }, "phase_correlation": round(correlation, 4),
                  "translation_east_north_m_s": None if baseline is None else
                  [round(float(baseline[0]), 4), round(float(-baseline[1]), 4)],
                  "numeric_sha256": sha256(array_buffer.getvalue()).hexdigest(),
                  "procesamiento_s": round(time.perf_counter() - started, 3)}
    return {"base_obs_id": latest, "base_observed_at": stamp(base.observed),
            "inputs": sources, "frames": frames, "status": "ready" if ready else "suspended",
            "reason": None if ready else "No quedó un horizonte con cobertura y tiempo suficientes.",
            "measurements": experiment}, array_buffer.getvalue()


def run(flags):
    configure_cpu()
    mode = "archive" if flags.archive_at else "local"
    requested = datetime.fromisoformat(flags.archive_at) if flags.archive_at else now()
    if requested.utcoffset() != timedelta(0):
        raise ValueError("El reloj de ensayo debe estar expresado en UTC.")
    if requested > now():
        raise ValueError("El reloj archivado no puede estar en el futuro.")
    directory = flags.output / mode
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / "actualizacion.lock"
    with lock.open("x", encoding="utf-8") as stream:
        stream.write(stamp(now()))
    try:
        measurement = {"schema_version": 1, "mode": mode, "scope": "local_experiment",
                       "issued_at": stamp(requested), "algorithm_version": VERSION,
                       "policy_sha256": digest(POLICY_PATH)}
        archive = None
        try:
            report_path = flags.report or (DEFAULT_REPORT if mode == "archive" else None)
            report = read_json(report_path, None) if report_path else report_from_manifest()
            if not report:
                raise Rejected("Falta un inventario de descargas verificadas.")
            result, archive = evaluate(directory, report, requested)
            if mode == "local" and now() - datetime.fromisoformat(result["base_observed_at"]) > timedelta(
                seconds=FRESH_SECONDS
            ):
                raise Rejected("La captura superó el límite de edad durante el cálculo.")
            measurement.update(result)
        except (Rejected, KeyError, OSError, RuntimeError, ValueError, cv2.error) as failure:
            measurement.update({"status": "suspended", "reason": str(failure), "frames": []})
        measurement["computed_at"] = stamp(now())
        if archive is not None and flags.evidence and "measurements" in measurement:
            numeric = measurement["measurements"]["numeric_sha256"]
            atomic_write(flags.evidence / f"Campos-{numeric[:16]}.npz", archive)
        content = json.dumps(measurement, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
        atomic_write(directory / "manifest.json", content)
        if flags.evidence:
            atomic_write(flags.evidence / f"Informe-{mode}.json", content)
        print(json.dumps({"mode": mode, "status": measurement["status"],
                          "reason": measurement["reason"],
                          "measurements": measurement.get("measurements"),
                          "frames": [[frame["horizon_min"], frame["status"], frame["coverage_fraction"]]
                                     for frame in measurement["frames"]]}, ensure_ascii=True), flush=True)
        return 0 if measurement["status"] == "ready" or flags.allow_suspended else 2
    finally:
        lock.unlink(missing_ok=True)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--report", type=Path, help="Inventario local alternativo de descargas verificadas.")
    args.add_argument("--archive-at", help="Reloj UTC histórico para repetir un ensayo archivado.")
    args.add_argument("--output", type=Path, default=TARGET)
    args.add_argument("--evidence", type=Path)
    args.add_argument("--allow-suspended", action="store_true",
                      help="Escribe el estado suspendido sin detener la publicación del visor.")
    return run(args.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
