"""Lee y valida el recorte ABI C13 con solicitudes HTTPS Range acotadas."""
from datetime import datetime
from hashlib import sha256
import http.client
import io
import time
from urllib.parse import urlsplit

from netCDF4 import num2date
import numpy as np
from pyproj import CRS

from raster_goes import WEB, grid

MAX_FILE_TRANSFER = 2_600_000
BLOCK = 65_536


class S3Ranges(io.RawIOBase):
    """Lector de bloques por rango con identidad ETag y presupuesto por objeto."""

    def __init__(self, scene, budget=None):
        super().__init__()
        url = urlsplit(scene.url)
        if url.scheme != "https" or url.netloc != "noaa-goes19.s3.amazonaws.com":
            raise ValueError("Origen no autorizado")
        self.scene = scene
        self.budget = budget
        self.path = url.path
        self.host = url.netloc
        self.pos = 0
        self.parts = {}
        self.receipts = []
        self.etag = None
        self.bytes_charged = 0
        self.client = http.client.HTTPSConnection(self.host, timeout=12)

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=io.SEEK_SET):
        start = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.scene.bytes}[whence]
        value = start + offset
        if not 0 <= value <= self.scene.bytes:
            raise ValueError("Posición HDF5 fuera del objeto")
        self.pos = value
        return self.pos

    def block(self, lower):
        if lower in self.parts:
            return self.parts[lower]
        upper = min(lower + BLOCK, self.scene.bytes) - 1
        size = upper - lower + 1
        for attempt in range(2):
            if self.bytes_charged + size > MAX_FILE_TRANSFER:
                raise ValueError("Presupuesto por objeto agotado")
            if self.budget is not None:
                if not self.budget.can_take(size):
                    raise ValueError("Presupuesto total de bloques agotado")
                self.budget.used += size
            self.bytes_charged += size
            try:
                headers = {"Range": f"bytes={lower}-{upper}", "Accept-Encoding": "identity"}
                if self.etag:
                    headers["If-Match"] = self.etag
                self.client.request("GET", self.path, headers=headers)
                with self.client.getresponse() as response:
                    if response.status in {429, 500, 502, 503, 504}:
                        raise ConnectionError(f"HTTP transitorio {response.status}")
                    if (response.status != 206
                            or response.getheader("Content-Range") != f"bytes {lower}-{upper}/{self.scene.bytes}"
                            or int(response.getheader("Content-Length", "0")) != size
                            or response.getheader("Content-Encoding", "identity") != "identity"):
                        raise ValueError(f"Respuesta no corresponde al rango solicitado: HTTP {response.status}")
                    tag = response.getheader("ETag")
                    if not tag or (self.etag and self.etag != tag):
                        raise ValueError("Identidad S3 inconsistente entre bloques")
                    self.etag = tag
                    block = response.read(size)
                    if len(block) != size:
                        raise ConnectionError("Bloque incompleto")
                self.parts[lower] = block
                self.receipts.append([lower, upper, sha256(block).hexdigest()])
                return block
            except (OSError, http.client.HTTPException):
                self.client.close()
                if attempt == 1:
                    raise
                time.sleep(.45)
        raise RuntimeError("Fallo inesperado del lector de rangos")

    def readinto(self, target):
        target = memoryview(target).cast("B")
        wanted = min(len(target), self.scene.bytes - self.pos)
        done = 0
        while done < wanted:
            lower = self.pos // BLOCK * BLOCK
            block = self.block(lower)
            start = self.pos - lower
            count = min(wanted - done, len(block) - start)
            target[done:done + count] = block[start:start + count]
            self.pos += count
            done += count
        return done

    def close(self):
        self.client.close()
        super().close()


def attr(item, name):
    value = item.attrs[name]
    if isinstance(value, np.ndarray) and value.size == 1:
        value = value.reshape(-1)[0]
    return value.decode("utf-8").rstrip("\x00") if isinstance(value, bytes) else value


def decode_region(source, scene, projected_bounds=None, grid_crs=WEB):
    start, end, created = scene.timing
    for tag, expected in zip(("time_coverage_start", "time_coverage_end", "date_created"),
                             (start, end, created)):
        if datetime.fromisoformat(attr(source, tag)) != expected:
            raise ValueError("Timestamps distintos de la clave ABI")
    cmi, dqf = source["CMI"], source["DQF"]
    if (attr(source, "platform_ID") != "G19" or int(source["band_id"][0]) != 13
            or attr(cmi, "units") != "K" or cmi.shape != dqf.shape
            or cmi.shape != (5424, 5424) or attr(dqf, "flag_meanings").split()[0] != "good_pixel_qf"
            or attr(cmi, "_Unsigned") != "true" or cmi.dtype.kind != "i" or cmi.dtype.itemsize != 2):
        raise ValueError("Producto ABI C13 incompatible")
    t = source["t"]
    observed = num2date(t[()].item(), attr(t, "units"), only_use_cftime_datetimes=False)
    observed = observed.replace(tzinfo=start.tzinfo)
    if abs((observed - (start + (end - start) / 2)).total_seconds()) > .1:
        raise ValueError("Punto medio inconsistente")
    projection = source[attr(cmi, "grid_mapping")]
    cf = {name: attr(projection, name) for name in projection.attrs if not name.startswith("_")}
    cf = {key: value.item() if isinstance(value, np.generic) else value for key, value in cf.items()}
    native = CRS.from_cf(cf)
    height = cf["perspective_point_height"]
    axes = []
    for label, direction in (("x", 1), ("y", -1)):
        var = source[label]
        if attr(var, "units") != "rad":
            raise ValueError("Unidades de rejilla ABI inválidas")
        scale = attr(var, "scale_factor")
        axis = (var[:] * scale + attr(var, "add_offset")).astype(np.float64) * height
        spacing = float(scale) * height
        if spacing * direction <= 0 or not np.allclose(np.diff(axis), spacing, rtol=.003):
            raise ValueError("Paso ABI incompatible")
        axes.append(axis[0] + spacing * np.arange(axis.size))
    ix, iy = grid(native, *axes, projected_bounds, grid_crs)
    left, top = int(ix.min()), int(iy.min())
    section = np.s_[top:int(iy.max()) + 1, left:int(ix.max()) + 1]
    raw = cmi[section][iy - top, ix - left]
    flags = dqf[section]
    quality = flags[iy - top, ix - left]
    converted = raw.view(np.dtype(raw.dtype.str.replace("i", "u")))
    lo, hi = attr(cmi, "valid_range")
    valid = ((quality == 0) & (raw != attr(cmi, "_FillValue"))
             & (converted >= lo) & (converted <= hi))
    kelvin = converted * attr(cmi, "scale_factor") + attr(cmi, "add_offset")
    kelvin = np.asarray(kelvin, dtype=np.float32)
    kelvin[~valid | ~np.isfinite(kelvin) | (kelvin <= 0)] = np.nan
    return kelvin, observed, cf, flags, float(axes[0][1] - axes[0][0])
