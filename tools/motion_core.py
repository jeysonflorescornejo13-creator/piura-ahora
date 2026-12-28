"""Campo de movimiento infrarrojo y advección semilagrangiana para ensayos locales."""
from dataclasses import dataclass
from datetime import datetime
import math

import cv2
import numpy as np

from raster_goes import DEPARTMENT, STEP_M, UTM, WGS, transform

HORIZONS = (10, 20, 30, 40, 50, 60)
HALO_CELLS = 58
HALO_M = HALO_CELLS * STEP_M
SPEED_LIMIT = 30.0
COVERAGE_LIMIT = .60
SOURCE_LIMIT = .95
FRESH_SECONDS = 1_200
PHASE_LIMIT = .12
STEP_SECONDS = 120
TEXTURE_K = 1.0


class Rejected(ValueError):
    """No hay soporte suficiente para una estimación de esta ejecución."""


@dataclass(frozen=True)
class Input:
    kelvin: np.ndarray
    observed: datetime
    scan_end: datetime
    available: datetime | None
    fetched: datetime | None


def configure_cpu():
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)


def bounds():
    projected = transform(WGS, UTM).transform_bounds(*DEPARTMENT, densify_pts=101)
    core = tuple(int(rounder(point / STEP_M) * STEP_M)
                 for point, rounder in zip(projected, (math.floor, math.floor, math.ceil, math.ceil)))
    west, south, east, north = core
    return core, (west - HALO_M, south - HALO_M, east + HALO_M, north + HALO_M)


def cells(shape):
    y, x = np.indices(shape, dtype=np.float32)
    return x, y


def portion(mask, area):
    return float(np.mean(mask[area]))


def validate_inputs(inputs, issued_at, area):
    if len(inputs) != 3:
        raise Rejected("Se requieren tres capturas consecutivas.")
    shape = inputs[-1].kelvin.shape
    if any(item.kelvin.shape != shape for item in inputs):
        raise Rejected("Las capturas no comparten la rejilla métrica.")
    cadence = [(b.observed - a.observed).total_seconds() for a, b in zip(inputs, inputs[1:])]
    if any(not 540 <= seconds <= 660 for seconds in cadence):
        raise Rejected("Hay huecos o capturas fuera de secuencia.")
    age = (issued_at - inputs[-1].observed).total_seconds()
    if not 0 <= age <= FRESH_SECONDS:
        raise Rejected("La última captura supera 20 min de antigüedad o es posterior a la emisión.")
    for item in inputs:
        if (item.available is None or item.fetched is None
                or not item.observed < item.scan_end <= item.available <= issued_at
                or not item.available <= item.fetched <= issued_at):
            raise Rejected("Falta comprobar la disponibilidad y adquisición de las tres capturas.")
        if portion(np.isfinite(item.kelvin), area) < SOURCE_LIMIT:
            raise Rejected("Cobertura observada insuficiente en el núcleo de Piura.")
    return cadence


def normalized(kelvin):
    return np.nan_to_num(np.clip((kelvin - 180) * (255 / 140), 0, 255), nan=0).astype(np.float32)


def motion_image(kelvin):
    gray = normalized(kelvin)
    mask = np.isfinite(kelvin)
    weights = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 4)
    smoothed = cv2.GaussianBlur(gray, (0, 0), 4)
    background = np.divide(smoothed, weights, out=np.zeros_like(gray), where=weights > .001)
    return np.where(mask, 2 * gray - background, background)


def sample(values, x, y):
    return cv2.remap(values, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)


def supported(mask, x, y):
    weight = sample(mask.astype(np.float32), x, y)
    height, width = mask.shape
    return (weight >= .999) & (x >= 0) & (y >= 0) & (x <= width - 1) & (y <= height - 1)


def diagnostic_support(kelvin):
    valid = np.isfinite(kelvin)
    filtered = cv2.erode(valid.astype(np.uint8), np.ones((9, 9), np.uint8),
                         borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    # Los ceros de relleno nunca llegan a la salida, gracias a la erosión anterior.
    centered = np.nan_to_num(kelvin - 250, nan=0)
    mean = cv2.boxFilter(centered, -1, (9, 9))
    square = cv2.boxFilter(centered * centered, -1, (9, 9))
    return filtered & (square - mean * mean >= TEXTURE_K ** 2)


def pair_motion(previous, recent, seconds):
    earlier, later = motion_image(previous), motion_image(recent)
    parameters = (.5, 3, 21, 4, 7, 1.5, 0)
    reverse = cv2.calcOpticalFlowFarneback(later, earlier, None, *parameters)
    forward = cv2.calcOpticalFlowFarneback(earlier, later, None, *parameters)
    x, y = cells(recent.shape)
    old_x, old_y = x + reverse[:, :, 0], y + reverse[:, :, 1]
    sampled_forward = sample(forward, old_x, old_y)
    residual = np.linalg.norm(reverse + sampled_forward, axis=2)
    velocity = -reverse * (STEP_M / seconds)
    speed = np.linalg.norm(velocity, axis=2)
    valid = (diagnostic_support(recent)
             & supported(diagnostic_support(previous), old_x, old_y)
             & np.isfinite(speed) & (speed <= SPEED_LIMIT) & (residual <= 1.5))
    return velocity, valid, old_x, old_y


def dense_motion(inputs, cadence):
    earlier, previous, recent = [item.kelvin for item in inputs]
    previous_motion, previous_valid, _, _ = pair_motion(earlier, previous, cadence[0])
    recent_motion, recent_valid, old_x, old_y = pair_motion(previous, recent, cadence[1])
    aligned = sample(previous_motion, old_x, old_y)
    mismatch = np.linalg.norm(recent_motion - aligned, axis=2)
    valid = recent_valid & supported(previous_valid, old_x, old_y) & (mismatch <= 8)
    combined = (2 * recent_motion + aligned) / 3
    combined[~valid] = 0
    return combined, valid


def global_motion(previous, recent, seconds):
    common = np.isfinite(previous) & np.isfinite(recent)
    if common.mean() < .70:
        return None, 0.0
    a, b = normalized(previous), normalized(recent)
    a = np.where(common, a - a[common].mean(), 0)
    b = np.where(common, b - b[common].mean(), 0)
    if a.std() < 1 or b.std() < 1:
        return None, 0.0
    window = cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F)
    shift, response = cv2.phaseCorrelate(a, b, window)
    velocity = np.asarray(shift, dtype=np.float32) * (STEP_M / seconds)
    if not np.isfinite(response) or not np.isfinite(velocity).all():
        return None, 0.0
    if response < PHASE_LIMIT or np.linalg.norm(velocity) > SPEED_LIMIT:
        return None, float(response)
    return velocity, float(response)


def pull(kelvin, x, y, trajectory):
    finite = np.isfinite(kelvin)
    valid = trajectory & supported(finite, x, y)
    result = sample(np.nan_to_num(kelvin, nan=0), x, y)
    result[~valid] = np.nan
    return result


def persistence(kelvin):
    return kelvin.copy()


def translate(kelvin, velocity, seconds):
    velocity = np.asarray(velocity, dtype=np.float32)
    x, y = cells(kelvin.shape)
    return pull(kelvin, x - velocity[0] * seconds / STEP_M,
                y - velocity[1] * seconds / STEP_M, np.ones(kelvin.shape, dtype=bool))


def advect(kelvin, velocity, valid):
    """Camina hacia atrás desde cada píxel de llegada y conserva toda pérdida de soporte."""
    x, y = cells(kelvin.shape)
    alive = valid.copy()
    rate = velocity / STEP_M
    elapsed = 0
    for horizon in HORIZONS:
        while elapsed < horizon * 60:
            step = min(STEP_SECONDS, horizon * 60 - elapsed)
            start_rate = sample(rate, x, y)
            mid_x = x - start_rate[:, :, 0] * (step / 2)
            mid_y = y - start_rate[:, :, 1] * (step / 2)
            alive &= supported(valid, mid_x, mid_y)
            midpoint_rate = sample(rate, mid_x, mid_y)
            x -= midpoint_rate[:, :, 0] * step
            y -= midpoint_rate[:, :, 1] * step
            alive &= supported(valid, x, y)
            elapsed += step
        yield horizon, pull(kelvin, x, y, alive)
