"""Actualiza el almacén regional y prepara el sitio para Pages."""
import argparse
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[1]
STORE = PROJECT / ".observaciones"
BUILD = PROJECT / "dist-public"
HEARTBEAT = timedelta(minutes=20)


def read_manifest(store):
    try:
        return json.loads((store / "manifest.json").read_bytes())
    except FileNotFoundError:
        return {}


def should_deploy(previous, current, *, manual=False):
    if current.get("mode") != "live" or not current.get("observations"):
        return False
    previous_frames = [(frame["id"], frame["checksum"]) for frame in previous.get("observations", [])]
    current_frames = [(frame["id"], frame["checksum"]) for frame in current["observations"]]
    if manual or previous_frames != current_frames or previous["status"] != current["status"]:
        return True
    checked = datetime.fromisoformat(current["last_checked_at"])
    prior_check = datetime.fromisoformat(previous["last_checked_at"])
    return checked - prior_check >= HEARTBEAT


def refresh():
    previous = read_manifest(STORE)
    subprocess.run([
        sys.executable, str(PROJECT / "tools/actualizar_goes.py"),
        "--live", "--regional", "--output", str(STORE), "--budget-bytes", "16000000",
    ], check=True)
    current = read_manifest(STORE)
    result = should_deploy(previous, current, manual=os.getenv("GITHUB_EVENT_NAME") in {"push", "workflow_dispatch"})
    latest = (current.get("observations") or [{}])[-1]
    previous_id = previous.get("latest_obs_id")
    report = {
        "event": os.getenv("GITHUB_EVENT_NAME", "local"),
        "source_status": current.get("status"),
        "checked_at": current.get("last_checked_at"),
        "observed_at": latest.get("observed_at"),
        "new_capture": bool(latest and latest.get("id") != previous_id),
        "publish": result,
    }
    print(json.dumps(report, ensure_ascii=False), flush=True)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as stream:
            print("## Revisión de GOES-19\n", file=stream)
            for key, value in report.items():
                print(f"- {key}: {value}", file=stream)
    print(f"publicar={str(result).lower()}", flush=True)
    if output := os.getenv("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            print(f"publicar={str(result).lower()}", file=stream)


def stage(store=STORE, build=BUILD):
    source = store / "manifest.json"
    raw = source.read_bytes()
    manifest = json.loads(raw)
    observations = manifest["observations"]
    if manifest["mode"] != "live" or not 1 <= len(observations) <= 13 or manifest["estimates"]:
        raise ValueError("Se necesita una ventana de observaciones reales")
    if not (build / "index.html").is_file() or (build / "laboratorio.html").exists():
        raise ValueError("Se necesita el compilado público")
    target = build / "observaciones"
    frames = target / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    for frame in observations:
        checksum = frame["checksum"]
        if not re.fullmatch(r"[0-9a-f]{64}", checksum) or frame["asset_url"] != f"frames/{checksum}.png":
            raise ValueError("Nombre de imagen inválido")
        data = (store / frame["asset_url"]).read_bytes()
        if len(data) != frame["size"]["bytes"] or sha256(data).hexdigest() != checksum:
            raise ValueError("Imagen distinta del manifiesto")
        (frames / f"{checksum}.png").write_bytes(data)
    # La gracia conserva imágenes del manifiesto anterior para pestañas abiertas.
    for extra in (store / "frames").glob("*.png"):
        if re.fullmatch(r"[0-9a-f]{64}", extra.stem) and not (frames / extra.name).exists():
            if extra.stat().st_size <= 250_000 and sha256(extra.read_bytes()).hexdigest() == extra.stem:
                shutil.copyfile(extra, frames / extra.name)
    (target / "manifest.json").write_bytes(raw)
    (build / ".nojekyll").touch()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("actualizar", "preparar"))
    args = parser.parse_args()
    if args.command == "actualizar":
        refresh()
    else:
        stage()
