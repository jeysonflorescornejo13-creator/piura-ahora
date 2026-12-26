"""Genera y actualiza instantáneas locales GOES-19 dentro de un presupuesto explícito."""
import argparse
from datetime import datetime, timedelta
import http.client
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from urllib.error import URLError
from xml.etree.ElementTree import ParseError

from goes_source import Budget, Scene, catalog, digest, download, newest_per_slot, now, stamp
from raster_goes import IR_BREAKS_C, PALETTE, frame_payload

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "Datos/Fase C/cache"
ARCHIVE = ROOT / "Datos/Fase A"
MANIFEST_HOME = ROOT / "Proyecto/.observaciones"
WINDOW = timedelta(hours=2)
SOURCE = {
    "id": "goes19-abi-c13", "name": "NOAA GOES‑19 ABI · banda 13",
    "homepage": "https://registry.opendata.aws/noaa-goes/",
    "access_method": "S3 HTTPS anónimo, ListObjectsV2 y objetos NetCDF4",
    "terms_checked_at": "2026-12-26", "attribution": "NOAA/NESDIS, vía NOAA NODD y AWS Open Data",
    "redistribution_status": "NOAA NODD, derivados atribuidos", "expected_interval_sec": 600,
    "maintainer": "Piura Ahora",
    "palette": {"breaks_c": IR_BREAKS_C, "rgba_cold_to_warm": PALETTE[1:], "missing_alpha": 0},
}


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def atomic_write(target, data):
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as stream:
        path = Path(stream.name)
        stream.write(data)
        stream.flush()
    try:
        for attempt in range(3):
            try:
                path.replace(target)
                return
            except PermissionError:
                if attempt == 2:
                    raise
                time.sleep(.05 * (attempt + 1))
    finally:
        path.unlink(missing_ok=True)


def archive_rows(report):
    if report:
        _, prior_receipts = archive_rows(None)
        prior_receipts.update({Path(row["url"]).name: row for row in report["downloads"]})
        return report["scenes"], prior_receipts
    listed = read_json(ROOT / "Pruebas/Fase A catálogo GOES.json", [])
    sizes = {Path(row["Key"]).name: row for row in listed}
    receipts = read_json(ROOT / "Pruebas/Fase A descargas.json", [])
    rows = [{
        "key": row["url"].split(".com/", 1)[1], "bytes": row["bytes"],
        "available_at": sizes.get(Path(row["url"]).name, {}).get("LastModified"),
        "first_seen_at": None, "path": str(ARCHIVE / Path(row["url"]).name),
    } for row in receipts]
    return rows, {Path(row["url"]).name: {**row, "fin": stamp(datetime.fromisoformat(row["finished"]))} for row in receipts}


def parse_optional(value):
    return datetime.fromisoformat(value) if value else None


def known_frames(directory):
    result = {}
    manifest = read_json(directory / "manifest.json", {})
    if manifest.get("schema_version") != 1:
        return result
    for frame in manifest.get("observations", []):
        if not isinstance(frame, dict) or not isinstance(frame.get("id"), str):
            continue
        sha = frame.get("checksum")
        if not isinstance(sha, str) or len(sha) != 64 or any(letter not in "0123456789abcdef" for letter in sha):
            continue
        asset = directory / "frames" / f"{sha}.png"
        if asset.is_file() and digest(asset) == sha:
            result[frame["id"]] = frame
    return result


def full_payload(scene, path, transfer, budget):
    if path is None:
        fallback = ARCHIVE / scene.name
        if fallback.is_file() and fallback.stat().st_size == scene.bytes:
            path = fallback
        else:
            path, transfer = download(scene, CACHE, budget)
    if path.stat().st_size != scene.bytes:
        raise ValueError("Tamaño incoherente")
    if transfer and digest(path) != transfer["sha256"]:
        raise ValueError("SHA-256 de origen incoherente")
    frame, data = frame_payload(path, scene, transfer["fin"] if transfer else None)
    return frame, data, transfer


def prune_frames(directory, ordered, checked_at):
    retained = {frame["checksum"] for frame in ordered}
    cutoff = (checked_at - timedelta(hours=24)).timestamp()
    for path in (directory / "frames").glob("*.png"):
        if path.stem not in retained and len(path.stem) == 64:
            try:
                if all(c in "0123456789abcdef" for c in path.stem) and path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError as error:
                print(json.dumps({"retention_warning": str(error)}), flush=True)


def run(directory, mode, budget, report, regional=None):
    checked_at = now()
    previous = known_frames(directory)
    frames = {}
    errors = []
    metadata_bytes = 0
    receipts = {}
    try:
        if mode == "live":
            objects, metadata_bytes = catalog(checked_at)
            pending = [(scene, None) for scene in objects]
        else:
            rows, receipts = archive_rows(report)
            paths = {row["key"]: ROOT / row["path"] for row in rows}
            objects = newest_per_slot(Scene(
                row["key"], row["bytes"], parse_optional(row["available_at"]),
                parse_optional(row["first_seen_at"])
            ) for row in rows)
            pending = [(scene, paths[scene.key]) for scene in objects]
    except (OSError, URLError, ValueError, KeyError, ParseError) as error:
        pending = []
        errors.append(str(error))

    newest = pending[-1][0].timing[0] if pending else checked_at
    pending = [(scene, path) for scene, path in pending if newest - scene.timing[0] <= WINDOW]
    for scene, path in reversed(pending):
        old = previous.get(scene.name[:-3])
        transfer = receipts.get(scene.name)
        try:
            if (old and old["source_bytes"] == scene.bytes and old["algorithm_version"] == "ir-c13-v1"
                    and (not transfer or old["fetched_at"] == transfer["fin"])):
                frames[old["id"]] = old
                continue
            if regional and path is None:
                frame, data = regional(scene, budget)
                transfer = frame["acquisition"]
            else:
                frame, data, transfer = full_payload(scene, path, transfer, budget)
            atomic_write(directory / frame["asset_url"], data)
            frames[frame["id"]] = frame
            print(json.dumps({
                "frame": frame["id"], "bytes": frame["size"]["bytes"],
                "list_seen_at": frame["first_seen_at"], "produced_at": stamp(now()),
                "transfer": transfer,
            }), flush=True)
        except (OSError, ValueError, KeyError, RuntimeError, IndexError, http.client.HTTPException) as error:
            errors.append(f"{scene.name}: {error}")

    if mode == "live":
        # Mantener escenas ya comprobadas si la lista/origen falla, con su edad real.
        for key, old in previous.items():
            if key not in frames:
                frames[key] = old
    by_slot = {}
    for candidate in sorted(frames.values(), key=lambda frame: frame["created_at"]):
        slot = int(datetime.fromisoformat(candidate["scan_start_at"]).timestamp()) // 600
        by_slot[slot] = candidate
    ordered = [by_slot[key] for key in sorted(by_slot)]
    latest = ordered[-1] if ordered else None
    if latest:
        cutoff = datetime.fromisoformat(latest["scan_start_at"]) - WINDOW
        ordered = [frame for frame in ordered if datetime.fromisoformat(frame["scan_start_at"]) >= cutoff]
    else:
        latest = None
    status = "unavailable" if not latest else "degraded" if errors or not pending else "ok"
    checked = stamp(checked_at)
    old_manifest = read_json(directory / "manifest.json", {})
    success = checked if latest and pending and not errors else old_manifest.get("last_success_at")
    manifest = {
        "schema_version": 1, "mode": mode, "generated_at": stamp(now()),
        "last_checked_at": checked, "last_success_at": success,
        "status": status, "latest_obs_id": latest["id"] if latest else None,
        "observations": ordered, "estimates": [],
        "unavailable_reason": (
            "Fuente incompleta o temporalmente sin respuesta" if status != "ok" else None
        ),
        "source_metadata": {
            **SOURCE, "access_method": (
                "S3 HTTPS anónimo, ListObjectsV2 y rangos HDF5" if regional else SOURCE["access_method"]
            ),
        },
    }
    atomic_write(directory / "manifest.json", json.dumps(manifest, ensure_ascii=False, allow_nan=False).encode())
    if regional:
        prune_frames(directory, ordered, checked_at)
    print(json.dumps({"mode": mode, "status": status, "manifest_bytes": (directory / "manifest.json").stat().st_size,
                      "frames": len(ordered), "catalog_bytes": metadata_bytes, "network_bytes": budget.used,
                      "errors": errors}, ensure_ascii=False), flush=True)
    return bool(ordered)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Autoriza acceso y descarga de NOAA.")
    parser.add_argument("--regional", action="store_true", help="Lee solo bloques del recorte. Requiere h5py.")
    parser.add_argument("--report", type=Path, help="Inventario reproducible de escenas locales.")
    parser.add_argument("--output", type=Path, default=MANIFEST_HOME)
    parser.add_argument("--budget-bytes", type=int)
    parser.add_argument("--watch-minutes", type=int, default=0)
    args = parser.parse_args()
    if args.budget_bytes is None:
        args.budget_bytes = 16_000_000 if args.regional else 250_000_000
    if not 0 <= args.budget_bytes <= 250_000_000 or not 0 <= args.watch_minutes <= 120:
        parser.error("Tope 250 MB y hasta 120 minutos por ejecución")
    if args.watch_minutes and not args.live:
        parser.error("--watch-minutes requiere --live")
    regional = None
    if args.regional:
        if not args.live:
            parser.error("--regional requiere --live")
        try:
            from goes_recorte import crop_payload
        except ImportError as error:
            parser.error(f"No se pudo cargar el lector regional: {error}")
        regional = crop_payload
    if args.live and args.report:
        parser.error("Elige actualizar de NOAA o reproducir un inventario local")
    report = read_json(args.report, None) if args.report else None
    if args.report and not report:
        parser.error("No se pudo leer el inventario indicado")
    mode = "live" if args.live else "archive"
    args.output.mkdir(parents=True, exist_ok=True)
    lock = args.output / "actualizacion.lock"
    try:
        with lock.open("x", encoding="ascii") as stream:
            import os
            stream.write(str(os.getpid()))
    except FileExistsError:
        parser.exit(2, "Otra actualización posee actualizacion.lock\n")
    try:
        budget = Budget(args.budget_bytes)
        end = time.monotonic() + args.watch_minutes * 60
        result = run(args.output, mode, budget, report, regional)
        while end - time.monotonic() >= 90:
            time.sleep(90)
            result = run(args.output, mode, budget, report, regional)
        return 0 if result else 1
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
