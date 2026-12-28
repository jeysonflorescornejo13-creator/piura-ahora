"""Verifica las métricas antes de ejecutar la comparación independiente."""
import json
from pathlib import Path
import sys
from datetime import datetime, timedelta
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import validar_movimiento as verification

CONFIG = json.loads((ROOT / "protocolo-e.json").read_text(encoding="utf-8"))


def checks_metrics():
    reference = np.full((40, 40), 273, dtype=np.float32)
    reference[10:25, 12:25] = 220
    common = np.ones(reference.shape, dtype=bool)
    common[:4] = False
    shifted = reference.copy()
    shifted[common] += 2
    shifted[~common] = 555
    error = verification.metrics(shifted, reference, common)
    assert error == {"mae_k": 2.0, "rmse_k": 2.0}
    same = verification.spatial(reference, reference, common, CONFIG)
    assert same["fss_3"] == same["fss_9"] == same["csi_frio"] == 1
    assert same["centroid_km"] == 0 and np.isclose(same["pearson"], 1)
    warm = np.full(reference.shape, 273, dtype=np.float32)
    no_event = verification.spatial(warm, warm, common, CONFIG)
    assert no_event["fss_3"] is None and no_event["pearson"] is None


def checks_decisions():
    records = [
        {
            "event": f"case-{case}", "horizon_min": 10, "status": "ok",
            "common_fraction": .9, "margen_simulado_s": 420,
            "methods": {name: {"mae_k": error, "rmse_k": error, "fss_9": .9}
                        for name, error in zip(verification.METHODS, (1, 2, 3))},
            "regional": {zone: dict(zip(verification.METHODS, (1, 2, 3)))
                         for zone in ("oeste", "este")},
        } for case in range(10)
    ]
    assert verification.summary(records, CONFIG)["10"]["accept_quantitative"]
    assert not verification.summary(records[:9], CONFIG)["10"]["accept_quantitative"]
    changed = records[0]["methods"]["flujo"]
    changed["mae_k"] = 8
    assert not verification.summary(records, CONFIG)["10"]["accept_quantitative"]


def checks_causality():
    base_clock = datetime.fromisoformat("2026-05-19T15:35:00Z")
    keys = {str(offset): f"scene-{offset}" for offset in [-20, -10, 0, *CONFIG["horizons_min"]]}
    values = np.full((128 + 116, 119 + 116), 251, dtype=np.float32)
    generated = [False]
    called = []

    def read(key):
        offset = int(key.removeprefix("scene-"))
        if offset > 0:
            assert generated[0], "El objetivo se abrió antes de calcular los campos"
        called.append(offset)
        point = base_clock + timedelta(minutes=offset)
        return values, {"observed_at": point.isoformat(), "scan_end_at": (point + timedelta(minutes=5)).isoformat(),
                        "available_at": (point + timedelta(minutes=5, seconds=30)).isoformat(), "key": key}

    def staged(*args):
        for horizon in CONFIG["horizons_min"]:
            yield horizon, values
        generated[0] = True

    with patch.object(verification, "read_data", read), patch.object(verification, "advect", staged), patch.object(
        verification, "global_motion", return_value=(np.zeros(2, dtype=np.float32), .8)
    ):
        detail = verification.compare({"id": "test", "keys_by_offset": keys}, CONFIG, False)
    assert called == [-20, -10, 0, 10, 20, 30, 40, 50, 60]
    assert all(row["status"] == "ok" and row["methods"]["flujo"]["mae_k"] == 0 for row in detail)


if __name__ == "__main__":
    verification.configure_cpu()
    checks_metrics()
    checks_decisions()
    checks_causality()
    print("MAE, RMSE, FSS nulo, máscara, criterios y separación temporal: superados.")
