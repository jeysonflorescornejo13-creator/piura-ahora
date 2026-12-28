"""Actualiza el almacén regional y prepara el sitio para Pages."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

PROJECT = Path(__file__).resolve().parents[1]
STORE = PROJECT / ".observaciones"
BUILD = PROJECT / "dist-public"
PUBLISHED = "https://jeysonflorescornejo13-creator.github.io/piura-ahora/observaciones/manifest.json"


def read_manifest(store):
    try:
        return json.loads((store / "manifest.json").read_bytes())
    except FileNotFoundError:
        return {}


def latest_capture(manifest):
    return max((
        datetime.fromisoformat(frame["observed_at"])
        for frame in manifest.get("observations", [])
    ), default=None)


def published_capture():
    run = os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    request = Request(f"{PUBLISHED}?run={run}-{attempt}", headers={"Cache-Control": "no-cache"})
    try:
        with urlopen(request, timeout=20) as response:
            manifest = json.load(response)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    capture = latest_capture(manifest)
    if manifest.get("mode") != "live" or capture is None:
        raise ValueError("El manifiesto publicado no contiene observaciones reales")
    return capture


def should_deploy(current, baseline, *, release=False):
    if current.get("mode") != "live":
        return False
    capture = latest_capture(current)
    return capture is not None and (release or baseline is None or capture > baseline)


def refresh():
    event = os.getenv("GITHUB_EVENT_NAME", "local")
    origin = os.getenv("PIURA_DISPATCH_ORIGIN") if event == "workflow_dispatch" else event
    release = event == "push" or (event == "workflow_dispatch" and origin == "manual")
    previous = latest_capture(read_manifest(STORE))
    if not release and event != "local":
        previous = max(filter(None, (previous, published_capture())), default=None)
    subprocess.run([
        sys.executable, str(PROJECT / "tools/actualizar_goes.py"),
        "--live", "--regional", "--output", str(STORE), "--budget-bytes", "16000000",
    ], check=True)
    current = read_manifest(STORE)
    capture = latest_capture(current)
    new_capture = capture is not None and (previous is None or capture > previous)
    result = should_deploy(current, previous, release=release)
    report = {
        "event": event,
        "origin": origin,
        "source_status": current.get("status"),
        "checked_at": current.get("last_checked_at"),
        "observed_at": capture.isoformat() if capture else None,
        "new_capture": new_capture,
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
    if not (build / "index.html").is_file() or not (build / "laboratorio.html").is_file():
        raise ValueError("Se necesita el compilado público y el módulo experimental")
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
    experiment_store = PROJECT / ".estimaciones/local"
    experiment_path = experiment_store / "manifest.json"
    experiment = json.loads(experiment_path.read_bytes())
    if (experiment.get("schema_version") != 1 or experiment.get("scope") != "local_experiment"
            or experiment.get("mode") != "local" or experiment.get("status") not in {"ready", "suspended"}
            or not isinstance(experiment.get("frames"), list)):
        raise ValueError("Manifiesto experimental incompatible")
    experiment_target = build / "estimaciones/local"
    experiment_frames = experiment_target / "frames"
    experiment_frames.mkdir(parents=True, exist_ok=True)
    for frame in experiment["frames"]:
        if not isinstance(frame, dict):
            raise ValueError("Horizonte experimental inválido")
        if frame.get("status") != "ready":
            continue
        checksum = frame.get("checksum")
        relative = frame.get("asset_url")
        size = frame.get("size")
        if (not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum)
                or relative != f"frames/{checksum}.png" or not isinstance(size, dict)
                or not isinstance(size.get("bytes"), int) or not 90 <= size["bytes"] <= 250_000):
            raise ValueError("Nombre de imagen experimental inválido")
        image = (experiment_store / relative).read_bytes()
        if len(image) != size["bytes"] or sha256(image).hexdigest() != checksum:
            raise ValueError("Imagen experimental distinta del manifiesto")
        (experiment_frames / f"{checksum}.png").write_bytes(image)
    (experiment_target / "manifest.json").write_bytes(experiment_path.read_bytes())
    (build / ".nojekyll").touch()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("actualizar", "preparar"))
    args = parser.parse_args()
    if args.command == "actualizar":
        refresh()
    else:
        stage()
