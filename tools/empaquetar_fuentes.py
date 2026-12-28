"""Exporta solo las fuentes y recursos de la versión satelital alojada."""
import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

PROJECT = Path(__file__).resolve().parents[1]
FILES = (
    ".github/workflows/piura-ahora.yml", ".gitignore",
    "index.html", "package-lock.json", "tsconfig.json", "vite.public.config.ts",
    "requirements-pages.txt", "requirements-avisos.txt", "src/avisos.ts", "src/demo.ts", "src/main.ts", "src/map.ts",
    "src/observations.ts", "src/styles.css", "tools/actualizar_goes.py",
    "tools/goes_ranges.py", "tools/goes_recorte.py", "tools/goes_source.py",
    "tools/publicar_pages.py", "tools/raster_goes.py", "tools/actualizar_avisos.py",
    "deploy/cloudflare/worker.mjs", "deploy/cloudflare/wrangler.toml",
)


def export(target):
    config = json.loads((PROJECT / "package.json").read_text(encoding="utf-8"))
    config["scripts"] = {"build:public": config["scripts"]["build:public"]}
    assets = sorted(path for path in (PROJECT / "public").rglob("*") if path.is_file())
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "w", ZIP_DEFLATED) as package:
        for name in FILES:
            package.write(PROJECT / name, name)
        for path in assets:
            package.write(path, path.relative_to(PROJECT).as_posix())
        package.writestr("package.json", json.dumps(config, indent=2) + "\n")
        package.write(PROJECT / "PAGES.md", "README.md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(args.output)
