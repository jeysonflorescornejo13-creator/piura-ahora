"""Empaqueta el visor estático con observaciones reales de archivo."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

APP = Path(__file__).resolve().parents[1]
ROOT_FILES = ("index.html", "app.webmanifest", "mapa-piura.geojson", "CREDITOS.txt", "LEAFLET-LICENSE.txt")
GUIDE = """Piura Ahora · Visor de archivo
Descomprime el ZIP. Desde la carpeta descomprimida ejecuta:
  python -m http.server 8000 --bind 127.0.0.1
Abre http://127.0.0.1:8000/ en tu navegador. Detén el servidor con Ctrl+C.
Requiere Python 3 y un navegador moderno. La animación usa capturas archivadas.
NOAA/NESDIS proporcionó los datos GOES-19. Piura Ahora los recortó y reproyectó.
Los enlaces oficiales requieren acceso a Internet. Créditos en CREDITOS.txt.
"""


def package(build, archive, target):
    sources = {name: (build / name).read_bytes() for name in ROOT_FILES}
    sources["index.html"] = sources["index.html"].replace(
        b'<html lang="es-PE">', b'<html lang="es-PE" data-observaciones="archivo">', 1
    )
    sources["index.html"] = re.sub(
        rb'\s*<a class="lab-entry" href="\./laboratorio\.html\?modo=local">.*?</a>',
        b"", sources["index.html"], count=1, flags=re.DOTALL,
    )
    for folder in ("assets", "icons"):
        items = sorted(path for path in (build / folder).iterdir()
                       if path.is_file() and "laboratorio" not in path.name)
        if not items:
            raise ValueError(f"Se requiere el compilado de build:public: {folder}")
        sources.update({f"{folder}/{path.name}": path.read_bytes() for path in items})
    raw = (archive / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    observations = manifest["observations"]
    if (manifest.get("schema_version") != 1 or manifest.get("mode") != "archive"
            or manifest.get("estimates") != [] or not 2 <= len(observations) <= 13):
        raise ValueError("Se necesita una ventana de archivo con al menos dos observaciones")
    sources["observaciones/manifest.json"] = raw
    for frame in observations:
        checksum = frame["checksum"]
        if not re.fullmatch(r"[a-f0-9]{64}", checksum):
            raise ValueError("Huella de imagen inválida")
        name = f"frames/{checksum}.png"
        png = (archive / name).read_bytes()
        if frame["asset_url"] != name or sha256(png).hexdigest() != checksum:
            raise ValueError("Imagen distinta del manifiesto")
        sources[f"observaciones/{name}"] = png
    sources["ABRIR.txt"] = GUIDE.encode()
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with ZipFile(temporary, "w", ZIP_DEFLATED) as bundle:
            for name, data in sorted(sources.items()):
                bundle.writestr(name, data)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=APP / "dist-public")
    parser.add_argument("--archive", type=Path, default=APP / ".observaciones")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    package(args.build, args.archive, args.output)


if __name__ == "__main__":
    main()
