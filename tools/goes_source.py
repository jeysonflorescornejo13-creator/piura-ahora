"""Acceso anónimo y acotado a los objetos C13 de GOES-19."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import file_digest
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, build_opener
from xml.etree import ElementTree

HOST = "https://noaa-goes19.s3.amazonaws.com"
PRODUCT = "ABI-L2-CMIPF"
KEY = re.compile(
    r"ABI-L2-CMIPF/(\d{4})/(\d{3})/(\d{2})/"
    r"OR_ABI-L2-CMIPF-M\dC13_G19_s(\d{14})_e(\d{14})_c(\d{14})\.nc"
)
HDF = b"\x89HDF\r\n\x1a\n"
MAX_FILE = 35_000_000
NS = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}


def now():
    return datetime.now(timezone.utc)


def stamp(value):
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def goes_time(value):
    return datetime.strptime(value[:-1], "%Y%j%H%M%S").replace(
        tzinfo=timezone.utc
    ) + timedelta(milliseconds=100 * int(value[-1]))


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, reader):
    opener = build_opener(NoRedirect())
    for attempt in range(3):
        try:
            with opener.open(url, timeout=12) as response:
                return reader(response)
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (URLError, TimeoutError, ConnectionError):
            if attempt == 2:
                raise
        time.sleep(1 << attempt)


@dataclass(frozen=True)
class Scene:
    key: str
    bytes: int
    available_at: datetime | None
    first_seen_at: datetime | None = None

    @property
    def name(self):
        return self.key.rsplit("/", 1)[-1]

    @property
    def timing(self):
        tags = KEY.fullmatch(self.key)
        if not tags:
            raise ValueError("Identificador GOES inválido")
        times = tuple(goes_time(value) for value in tags.groups()[3:])
        if times[0].strftime("%Y%j%H") != "".join(tags.groups()[:3]):
            raise ValueError("Prefijo incoherente con captura")
        return times

    @property
    def url(self):
        if not KEY.fullmatch(self.key):
            raise ValueError("Identificador GOES inválido")
        return f"{HOST}/{self.key}"


def newest_per_slot(scenes):
    picked = {}
    for scene in scenes:
        start, end, created = scene.timing
        slot = int(start.timestamp()) // 600
        if not start < end <= created or (end - start).total_seconds() > 600:
            continue
        if slot not in picked or created > picked[slot].timing[2]:
            picked[slot] = scene
    return [picked[key] for key in sorted(picked)]


def catalog(checked_at, hours=3):
    hour = checked_at.replace(minute=0, second=0, microsecond=0)
    entries = []
    xml_bytes = 0
    for offset in range(hours):
        prefix = f"{PRODUCT}/{hour - timedelta(hours=offset):%Y/%j/%H}/OR_{PRODUCT}-M"
        # El modo 6 es el probado. La selección C13/G19 se valida por clave.
        query = urlencode({"list-type": "2", "prefix": prefix + "6C13_G19_", "max-keys": 20})
        query_url = f"{HOST}/?{query}"
        data = request(query_url, lambda response: response.read(32_769))
        seen = now()
        xml_bytes += len(data)
        if len(data) > 32_768:
            raise ValueError("Catálogo supera el límite")
        listing = ElementTree.fromstring(data)
        if listing.findtext("s:IsTruncated", namespaces=NS) != "false":
            raise ValueError("Catálogo incompleto o inesperado")
        for row in listing.findall("s:Contents", NS):
            key = row.findtext("s:Key", namespaces=NS) or ""
            size = int(row.findtext("s:Size", namespaces=NS) or 0)
            if not KEY.fullmatch(key) or not 0 < size <= MAX_FILE:
                continue
            available = datetime.fromisoformat(row.findtext("s:LastModified", namespaces=NS))
            scene = Scene(key, size, available, seen)
            if scene.timing[1] <= available <= seen + timedelta(seconds=5):
                entries.append(scene)
    return newest_per_slot(entries), xml_bytes


class Budget:
    def __init__(self, limit):
        self.limit = limit
        self.used = 0

    def can_take(self, size):
        return size <= self.limit - self.used


def download(scene, directory, budget):
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / scene.name
    if target.is_file() and target.stat().st_size == scene.bytes:
        return target, None

    def read(response):
        if not budget.can_take(scene.bytes):
            raise ValueError("Presupuesto de transferencia agotado")
        if int(response.headers.get("Content-Length", 0)) != scene.bytes:
            raise ValueError("Tamaño de origen cambió")
        started = now()
        temporary = None
        try:
            with NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as output:
                temporary = Path(output.name)
                written = 0
                while written < scene.bytes:
                    chunk = response.read(min(262_144, scene.bytes - written))
                    if not chunk:
                        raise ConnectionError("Descarga incompleta")
                    written += len(chunk)
                    budget.used += len(chunk)
                    output.write(chunk)
            with temporary.open("rb") as stream:
                if stream.read(len(HDF)) != HDF:
                    raise ValueError("Firma HDF5 inválida")
            temporary.replace(target)
            return target, {"url": scene.url, "bytes": written, "inicio": stamp(started),
                            "fin": stamp(now()), "sha256": digest(target)}
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    if not budget.can_take(scene.bytes):
        raise ValueError("Presupuesto de transferencia agotado")
    return request(scene.url, read)
