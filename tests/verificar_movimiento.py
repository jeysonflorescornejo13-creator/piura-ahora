"""Pruebas deterministas del motor de movimiento. Sin acceso a red ni datos futuros."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

import cv2
import numpy as np

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parent
sys.path.insert(0, str(PROJECT / "tools"))

from motion_core import (
    HALO_CELLS, HORIZONS, Input, Rejected, advect, bounds, configure_cpu,
    dense_motion, global_motion, persistence, translate, validate_inputs,
)


def synthetic():
    rng = np.random.default_rng(812)
    noise = rng.normal(0, 12, size=(172, 192)).astype(np.float32)
    smooth = cv2.GaussianBlur(noise, (0, 0), 1.6)
    y, x = np.indices(smooth.shape)
    return (258 + 10 * np.sin(x / 9) + 8 * np.cos((x + y * 1.4) / 11) + smooth).astype(np.float32)


def move(kelvin, dx, dy):
    matrix = np.array([[1, 0, dx], [0, 1, dy]], dtype=np.float32)
    return cv2.warpAffine(kelvin, matrix, kelvin.shape[::-1], flags=cv2.INTER_NEAREST,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=float("nan"))


def reject(inputs, clock, area, message):
    try:
        validate_inputs(inputs, clock, area)
    except Rejected as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError(f"Control no se aplicó: {message}")


def experiment():
    start = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    dx, dy = 3, -2
    field = synthetic()
    inputs = []
    for index in range(3):
        observed = start + timedelta(minutes=10 * index)
        inputs.append(Input(move(field, dx * index, dy * index), observed,
                            observed + timedelta(minutes=4), observed + timedelta(minutes=5),
                            observed + timedelta(minutes=6)))
    clock = inputs[-1].observed + timedelta(minutes=7)
    area = np.s_[42:-42, 42:-42]
    cadence = validate_inputs(inputs, clock, area)
    expected = np.array([dx, dy]) * (2000 / 600)
    motion, valid = dense_motion(inputs, cadence)
    median = np.median(motion[area][valid[area]], axis=0)
    residual = np.linalg.norm(motion[area][valid[area]] - expected, axis=1)
    assert valid[area].mean() > .95 and np.linalg.norm(median - expected) < .9
    assert np.median(residual) < 1.1
    baseline, corr = global_motion(inputs[-2].kelvin, inputs[-1].kelvin, 600)
    assert baseline is not None and np.linalg.norm(baseline - expected) < 1.6
    assert np.array_equal(persistence(inputs[-1].kelvin), inputs[-1].kelvin, equal_nan=True)
    uniform = np.broadcast_to(expected.astype(np.float32), (*field.shape, 2)).copy()
    elapsed = list(advect(inputs[-1].kelvin, uniform, np.ones(field.shape, dtype=bool)))
    assert tuple(horizon for horizon, _ in elapsed) == HORIZONS
    for horizon, estimate in elapsed:
        later = move(inputs[-1].kelvin, dx * (horizon // 10), dy * (horizon // 10))
        assert np.allclose(estimate[area], later[area], atol=.7, equal_nan=False)
        assert np.allclose(translate(inputs[-1].kelvin, expected, horizon * 60)[area],
                           later[area], atol=1e-4)
    assert np.isnan(elapsed[-1][1][:, :18]).all()
    invalid = np.ones(field.shape, dtype=bool)
    invalid[:, 47:52] = False
    _, with_gap = list(advect(inputs[-1].kelvin, uniform, invalid))[-1]
    assert np.isnan(with_gap[70:100, 53:65]).all()
    wrong = [inputs[0], inputs[0], inputs[2]]
    reject(wrong, clock, area, "huecos")
    reject(inputs, clock + timedelta(minutes=14), area, "20 min")
    reject(inputs, inputs[-1].observed + timedelta(minutes=3), area, "adquisición")
    reject(inputs[:-1] + [replace(inputs[-1], kelvin=np.full(field.shape, np.nan))],
           clock, area, "Cobertura")
    still = [replace(item, kelvin=np.full(field.shape, 250, dtype=np.float32)) for item in inputs]
    assert not dense_motion(still, cadence)[1].any()
    # Patrones con diferente desplazamiento al oeste y al este del dominio.
    diverse = []
    for index, item in enumerate(inputs):
        left = move(field, 2 * index, index)
        right = move(field, -2 * index, -index)
        combined = np.concatenate((left[:, :96], right[:, 96:]), axis=1)
        combined[:, 89:103] = np.nan
        diverse.append(replace(item, kelvin=combined))
    flow, mask = dense_motion(diverse, cadence)
    west = np.s_[35:135, 30:66]
    east = np.s_[35:135, 127:163]
    assert np.median(flow[west][mask[west], 0]) > 5
    assert np.median(flow[east][mask[east], 0]) < -5
    core, expanded = bounds()
    assert HALO_CELLS == 58 and core[0] - expanded[0] == 116_000
    return {
        "expected_east_south_m_s": expected.tolist(),
        "dense_median_east_south_m_s": median.astype(float).round(4).tolist(),
        "dense_median_error_m_s": round(float(np.median(residual)), 4),
        "synthetic_valid_fraction": round(float(valid[area].mean()), 4),
        "phase_east_south_m_s": baseline.astype(float).round(4).tolist(),
        "phase_response": round(corr, 4),
        "horizons_verified": list(HORIZONS),
        "gates": ["huecos", "caducidad", "adquisición", "DQF", "textura", "trayectoria sin soporte"],
    }


def exported():
    root = PROJECT / ".estimaciones"
    archive = json.loads((root / "archive/manifest.json").read_text(encoding="utf-8"))
    local = json.loads((root / "local/manifest.json").read_text(encoding="utf-8"))
    assert archive["mode"] == "archive" and archive["status"] == "ready"
    assert local["mode"] == "local" and local["status"] == "suspended" and local["frames"] == []
    base = datetime.fromisoformat(archive["base_observed_at"])
    issued = datetime.fromisoformat(archive["issued_at"])
    assert len(archive["inputs"]) == 3
    assert all(datetime.fromisoformat(scene["fetched_at"]) <= issued for scene in archive["inputs"])
    assert tuple(frame["horizon_min"] for frame in archive["frames"]) == HORIZONS
    for shot in archive["frames"]:
        assert shot["kind"] == "SAT_CLOUD_ESTIMATE" and "observed_at" not in shot
        assert datetime.fromisoformat(shot["valid_at"]) - base == timedelta(minutes=shot["horizon_min"])
        if shot["status"] == "ready":
            raw = (root / "archive" / shot["asset_url"]).read_bytes()
            assert sha256(raw).hexdigest() == shot["checksum"] and len(raw) == shot["size"]["bytes"]
            assert struct.unpack_from("!II", raw, 16) == (shot["size"]["width"], shot["size"]["height"])
            assert datetime.fromisoformat(shot["valid_at"]) > issued
        else:
            assert "asset_url" not in shot
    return {
        "archived_ready": [shot["horizon_min"] for shot in archive["frames"] if shot["status"] == "ready"],
        "archived_expired": [shot["horizon_min"] for shot in archive["frames"] if shot["status"] == "expired"],
        "local_suspended": local["reason"],
    }


if __name__ == "__main__":
    configure_cpu()
    report = {"synthetic": experiment(), "exported": exported()}
    result = ROOT / "Pruebas/Fase D/Verificacion.json"
    result.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True))
