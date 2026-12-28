"""Resume dos capas públicas de SENAMHI para el visor de Piura."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
GEOSERVER = "https://idesep.senamhi.gob.pe/geoserver"
BULLETIN = "https://www.senamhi.gob.pe/servicios/?p=aviso-activacion-quebrada"
PERU = timezone(timedelta(hours=-5))
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
LEVELS = {"moderada": "amarillo", "fuerte": "naranja", "extrema": "rojo"}
PLACE_NAME = {
    "FRIAS": "Frías", "HUARMACA": "Huarmaca", "JILILI": "Jililí", "LANCONES": "Lancones",
    "LOS ORGANOS": "Los Órganos", "MORROPON": "Morropón", "SICCHEZ": "Sícchez",
    "SUYO": "Suyo", "YAMANGO": "Yamango",
}


def download(url, limit):
    request = Request(url, headers={"User-Agent": "Piura-Ahora/1.0"})
    for attempt in range(2):
        try:
            with urlopen(request, timeout=12) as response:
                raw = response.read(limit + 1)
            break
        except (URLError, TimeoutError) as error:
            if attempt or isinstance(error, HTTPError):
                raise
    if len(raw) > limit:
        raise ValueError("Respuesta de SENAMHI por encima del límite")
    return raw


def wfs(workspace, layer, limit, **options):
    query = urlencode({
        "service": "WFS", "version": "1.1.0", "request": "GetFeature",
        "typeName": f"{workspace}:{layer}", "outputFormat": "application/json",
        "srsName": "EPSG:4326", "maxFeatures": limit, **options,
    })
    data = json.loads(download(f"{GEOSERVER}/{workspace}/wfs?{query}", 2_000_000))
    rows = data.get("features")
    if data.get("type") != "FeatureCollection" or not isinstance(rows, list):
        raise ValueError("Respuesta WFS inválida")
    if data.get("totalFeatures") != len(rows):
        raise ValueError("Respuesta WFS incompleta")
    return rows


class BulletinText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.ignored = False

    def handle_starttag(self, tag, attrs):
        if tag in {"style", "script"}:
            self.ignored = True

    def handle_endtag(self, tag):
        if tag in {"style", "script"}:
            self.ignored = False

    def handle_data(self, data):
        if not self.ignored and data.strip():
            self.parts.append(" ".join(data.split()))


def bulletin_window(raw, day):
    document = BulletinText()
    document.feed(raw.decode("utf-8"))
    text = " ".join(document.parts)
    bulletin = re.search(
        r"N[°º]\s*(\d+)\s*-\s*(\d{4})\s+NIVEL\s+\w+\s+"
        r"AVISO DE CORTO PLAZO ANTE POSIBLE ACTIVACIÓN DE QUEBRADAS\s+"
        r"Fecha de inicio:\s*\w+\s+(\d{1,2})\s+(\w+)\s+(\d{4})\s*-\s*"
        r"(\d{1,2}):(\d{2})\s*horas\s+Duración:\s*(\d+)\s*(?:hrs|horas)\b",
        text, re.IGNORECASE,
    )
    if not bulletin:
        return {}
    number, year, day_number, month, start_year, hour, minute, hours = bulletin.groups()
    start = datetime(int(start_year), MONTHS.index(month.lower()) + 1, int(day_number),
                     int(hour), int(minute), tzinfo=PERU)
    if year != start_year or start.date() != day or int(hours) != 24:
        return {}
    return {
        "number": int(number), "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=int(hours))).isoformat(),
    }


def place_name(value):
    words = [word.lower() if i and word in {"DE", "DEL", "LA", "LAS", "LOS", "EL", "Y"}
             else word.capitalize() for i, word in enumerate(value.split())]
    return PLACE_NAME.get(value, " ".join(words))


def ravine_groups(rows, bulletin, now):
    if not rows:
        return []
    entries = [row["properties"] for row in rows]
    if any(p["nombdep"].strip().upper() != "PIURA" for p in entries):
        raise ValueError("El filtro del GeoServer devolvió zonas fuera de Piura")
    days = [date.fromisoformat(p["fecha"].removesuffix("Z")) for p in entries]
    day = max(days)
    today = now.astimezone(PERU).date()
    if day > today or day < today - timedelta(days=1):
        raise ValueError("Fecha de quebradas fuera de la ventana reciente")
    by_level = defaultdict(lambda: defaultdict(set))
    for entry, entry_day in zip(entries, days, strict=True):
        if entry_day != day:
            continue
        match = re.search(r"\bmagnitud (moderada|fuerte|extrema)\b", entry["descripcion"], re.I)
        level = LEVELS[match[1].lower()] if match else "sin_dato"
        province = place_name(entry["nombprov"])
        district = place_name(entry["nombdist"])
        if not province or not district:
            raise ValueError("Un registro de quebradas llegó sin zona")
        by_level[level][province].add(district)
    window = bulletin_window(bulletin, day)
    if day != today and not window:
        raise ValueError("No se pudo confirmar la vigencia del aviso anterior")
    return [
        {"level": level, "date": day.isoformat(), **window, "zones": [
            {"province": province, "districts": sorted(districts)}
            for province, districts in sorted(zones.items())
        ]}
        for level, zones in by_level.items()
    ]


def ravines(now):
    rows = wfs("g_acti_quebrada", "view_av_activ_qdra", 2500, CQL_FILTER="nombdep='PIURA'",
               propertyName="fecha,descripcion,nombdep,nombprov,nombdist")
    try:
        bulletin = download(BULLETIN, 450_000) if rows else b""
    except (OSError, ValueError):
        bulletin = b""
    return ravine_groups(rows, bulletin, now)


def event_time(value):
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("Hora de SENAMHI sin zona horaria")
    return instant


def meteorological_groups(rows, now):
    if not rows:
        return []
    from shapely import make_valid
    from shapely.geometry import shape

    geography = json.loads((ROOT / "public/mapa-piura.geojson").read_bytes())
    provinces = {
        feature["properties"]["name"]: make_valid(shape(feature["geometry"]))
        for feature in geography["features"] if feature["properties"]["layer"] == "province"
    }
    matches = defaultdict(set)
    for row in rows:
        props = row["properties"]
        start, end = event_time(props["fech_ini"]), event_time(props["fech_fin"])
        if end <= now or end <= start:
            continue
        polygon = make_valid(shape(row["geometry"]))
        hits = {name for name, province in provinces.items() if province.intersection(polygon).area > 0}
        if not hits:
            continue
        level = props["nivel"].lower().removeprefix("nivel").strip()
        matches[(props["nro_aviso"], level, start, end)].update(hits)
    return [
        {"number": number, "level": level if level in LEVELS.values() else "sin_dato",
         "starts_at": start.isoformat(), "ends_at": end.isoformat(),
         "zones": [{"province": province, "districts": []} for province in sorted(hits)]}
        for (number, level, start, end), hits in matches.items()
    ]


def meteorological(now):
    beginning = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    limit = (now + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = wfs(
        "g_aviso", "view_aviso", 60,
        CQL_FILTER=f"fech_fin > {beginning} AND fech_ini <= {limit} AND BBOX(geom,-81.6,-6.5,-78.9,-3.9,'EPSG:4326')",
        propertyName="nro_aviso,nivel,fech_ini,fech_fin,geom",
    )
    return meteorological_groups(rows, now)


def query(function, now):
    try:
        notices = function(now)
    except Exception as error:
        print(f"{function.__name__}: {type(error).__name__} ({error})", flush=True)
        return {"status": "unavailable", "notices": []}
    return {"status": "ok" if notices else "empty", "notices": notices}


def update(output, now):
    with ThreadPoolExecutor(max_workers=2) as executor:
        weather = executor.submit(query, meteorological, now)
        stream = executor.submit(query, ravines, now)
        data = {"version": 1, "region": "Piura", "checked_at": now.isoformat(),
                "meteorological": weather.result(), "ravines": stream.result()}
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    if len(raw) > 50_000:
        raise ValueError("El resumen supera el límite para el visor")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp")
    temporary.write_bytes(raw)
    temporary.replace(output)
    print(json.dumps({name: {"status": data[name]["status"], "notices": len(data[name]["notices"])}
                      for name in ("meteorological", "ravines")}, ensure_ascii=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=ROOT / ".avisos" / "avisos.json")
    update(cli.parse_args().output, datetime.now(timezone.utc))
