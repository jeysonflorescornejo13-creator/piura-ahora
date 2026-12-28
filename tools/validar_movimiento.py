"""Compara los tres métodos congelados sobre el conjunto preespecificado de Piura."""
import argparse
import csv
from datetime import datetime, timedelta
from hashlib import sha256
import io
import json
from pathlib import Path

import cv2
import numpy as np

from actualizar_goes import ROOT, atomic_write
from goes_source import stamp
from motion_core import (HALO_CELLS, HORIZONS, Input, Rejected, advect, bounds, configure_cpu,
                         dense_motion, global_motion, persistence, translate, validate_inputs)
from raster_goes import STEP_M

PROJECT = ROOT / "Proyecto"
PROTOCOL = PROJECT / "protocolo-e.json"
OUTPUT = ROOT / "Datos/Fase E"
EVIDENCE = ROOT / "Pruebas/Fase E"
METHODS = ("flujo", "persistencia", "traslacion")
AREA = np.s_[HALO_CELLS:-HALO_CELLS, HALO_CELLS:-HALO_CELLS]


def read_data(key):
    if key is None:
        raise FileNotFoundError("El catálogo dejó el intervalo vacío")
    name = Path(key).stem
    record = OUTPUT / "recortes" / f"{name}.json"
    binary = record.with_suffix(".npz")
    meta = json.loads(record.read_text(encoding="utf-8"))
    payload = binary.read_bytes()
    zone = bounds()[1]
    if (key != meta["key"] or sha256(payload).hexdigest() != meta["subset_sha256"]
            or list(zone) != meta["bounds"] or meta["grid"] != "EPSG:32717"
            or meta["spacing_m"] != STEP_M):
        raise ValueError("Evidencia o rejilla distinta del recorte archivado")
    with np.load(io.BytesIO(payload), allow_pickle=False) as source:
        kelvin = source["kelvin"]
    if kelvin.shape != ((zone[3] - zone[1]) // STEP_M, (zone[2] - zone[0]) // STEP_M):
        raise ValueError("Dimensiones de rejilla incompatibles")
    return kelvin, meta


def metrics(values, observed, common):
    error = values[common].astype(np.float64) - observed[common]
    return {"mae_k": float(np.mean(np.abs(error))), "rmse_k": float(np.sqrt(np.mean(error**2)))}


def as_scalar(value):
    return None if not np.isfinite(value) else float(value)


def mask_fractions(binary, valid, width, support):
    count = cv2.boxFilter(valid.astype(np.float32), -1, (width, width), normalize=False,
                          borderType=cv2.BORDER_CONSTANT)
    counts = cv2.boxFilter(binary.astype(np.float32), -1, (width, width), normalize=False,
                           borderType=cv2.BORDER_CONSTANT)
    neighborhood = valid & (count >= support * width**2)
    return counts[neighborhood] / count[neighborhood]


def spatial(values, observed, common, config):
    cold = config["threshold_cold_k"]
    prediction = common & (values <= cold)
    truth = common & (observed <= cold)
    union = int(np.sum(prediction | truth))
    score = {"csi_frio": float(np.sum(prediction & truth) / union) if union else None}
    x, y = values[common].astype(np.float64), observed[common].astype(np.float64)
    score["pearson"] = as_scalar(np.corrcoef(x, y)[0, 1]) if np.std(x) > 0 and np.std(y) > 0 else None
    if min(np.count_nonzero(prediction), np.count_nonzero(truth)) >= config["min_cold_pixels_centroid"]:
        a = np.argwhere(prediction).mean(axis=0)
        b = np.argwhere(truth).mean(axis=0)
        score["centroid_km"] = float(np.linalg.norm(a - b) * STEP_M / 1000)
    else:
        score["centroid_km"] = None
    for width in config["fss_windows_px"]:
        a = mask_fractions(prediction, common, width, config["fss_window_support_min"])
        b = mask_fractions(truth, common, width, config["fss_window_support_min"])
        components = float(np.sum(a*a + b*b))
        score[f"fss_{width}"] = float(1 - np.sum((a-b)**2) / components) if components else None
    return score


def blank_rows(event, config, status, reason):
    return [{"event": event["id"], "horizon_min": horizon, "status": status, "reason": reason}
            for horizon in config["horizons_min"]]


def diagnostic_image(event, horizon, predictions, truth, common):
    if event not in {"E01", "E07", "E10"} or horizon not in {30, 60}:
        return
    panels = []
    for name in METHODS:
        delta = np.abs(predictions[name] - truth)
        heat = cv2.applyColorMap(np.where(common, np.minimum(delta / 20, 1) * 255, 0).astype(np.uint8),
                                 cv2.COLORMAP_INFERNO)
        heat[~common] = (180, 180, 180)
        heat = cv2.resize(heat, None, fx=1.65, fy=1.65, interpolation=cv2.INTER_NEAREST)
        panel = cv2.copyMakeBorder(heat, 28, 4, 4, 4, cv2.BORDER_CONSTANT, value=(248, 248, 248))
        cv2.putText(panel, name, (7, 20), cv2.FONT_HERSHEY_SIMPLEX, .50, (30, 30, 30), 1, cv2.LINE_AA)
        panels.append(panel)
    combined = cv2.hconcat(panels)
    combined = cv2.copyMakeBorder(combined, 0, 35, 0, 0, cv2.BORDER_CONSTANT, value=(248, 248, 248))
    gradient = np.tile(np.arange(256, dtype=np.uint8), (8, 1))
    combined[-26:-18, 10:266] = cv2.applyColorMap(gradient, cv2.COLORMAP_INFERNO)
    cv2.putText(combined, "0 a 20 K de error absoluto. Gris: sin soporte comun.",
                (10, combined.shape[0] - 4), cv2.FONT_HERSHEY_SIMPLEX, .47, (30, 30, 30), 1, cv2.LINE_AA)
    ok, buffer = cv2.imencode(".png", combined)
    if ok:
        atomic_write(EVIDENCE / "Mapas" / f"{event}-h{horizon}.png", buffer.tobytes())


def compare(event, config, write_maps):
    keys = event["keys_by_offset"]
    try:
        selected = [read_data(keys[str(offset)]) for offset in (-20, -10, 0)]
    except FileNotFoundError as error:
        return blank_rows(event, config, "faltan_entradas", str(error))
    inputs = []
    for kelvin, meta in selected:
        available = datetime.fromisoformat(meta["available_at"])
        fetched = available + timedelta(seconds=config["simulated_ingestion_s"])
        inputs.append(Input(kelvin, datetime.fromisoformat(meta["observed_at"]),
                            datetime.fromisoformat(meta["scan_end_at"]), available, fetched))
    issued = max(source.fetched for source in inputs)
    base = inputs[-1]
    try:
        cadence = validate_inputs(inputs, issued, AREA)
    except Rejected as error:
        return blank_rows(event, config, "entrada_rechazada", str(error))

    # Materializar los tres métodos antes de abrir ningún campo objetivo.
    velocity, valid = dense_motion(inputs, cadence)
    shift, response = global_motion(inputs[-2].kelvin, base.kelvin, cadence[-1])
    dense = {horizon: values[AREA].copy() for horizon, values in advect(base.kelvin, velocity, valid)}
    global_predictions = {} if shift is None else {
        horizon: translate(base.kelvin, shift, horizon * 60)[AREA] for horizon in HORIZONS
    }
    fixed = persistence(base.kelvin[AREA])
    west = bounds()[0][0]
    stripes = west + (np.arange(fixed.shape[1]) + .5) * STEP_M < config["east_cut_easting_m"]
    output = []
    for horizon in config["horizons_min"]:
        valid_at = base.observed + timedelta(minutes=horizon)
        row = {
            "event": event["id"], "horizon_min": horizon, "status": "ok",
            "base_obs_at": stamp(base.observed), "issued_at_sim": stamp(issued),
            "valid_at": stamp(valid_at), "margen_simulado_s": (valid_at - issued).total_seconds(),
            "fase_respuesta": response,
            "input_keys": [meta["key"] for _, meta in selected],
        }
        output.append(row)
        if valid_at <= issued:
            row["status"] = "vencido"
            continue
        try:
            array, meta = read_data(keys[str(horizon)])
        except FileNotFoundError:
            row["status"] = "falta_objetivo"
            continue
        observed = array[AREA]
        actual_at = datetime.fromisoformat(meta["observed_at"])
        row["target_key"] = meta["key"]
        if actual_at <= base.observed or abs((actual_at - valid_at).total_seconds()) > config["max_target_mismatch_s"]:
            row["status"] = "objetivo_fuera_de_tiempo"
            continue
        target_mask = np.isfinite(observed)
        shared_source = target_mask & np.isfinite(fixed)
        if shared_source.any():
            cold = config["threshold_cold_k"]
            initial = float(np.mean(fixed[shared_source] <= cold))
            later = float(np.mean(observed[shared_source] <= cold))
            row["fraccion_fria_base"] = initial
            row["fraccion_fria_objetivo"] = later
            row["escenario_ir"] = "aumento_frio" if later - initial >= .10 else (
                "disminucion_frio" if initial - later >= .10 else
                "baja_fraccion_fria" if initial < .10 and later < .10 else "variacion_moderada")
        predictions = {"flujo": dense[horizon], "persistencia": fixed,
                       "traslacion": global_predictions.get(horizon)}
        row["target_valid_fraction"] = float(np.mean(target_mask))
        row["coverage"] = {
            method: float(np.mean(np.isfinite(array) & target_mask)) if array is not None else 0
            for method, array in predictions.items()
        }
        if shift is None:
            row["status"] = "traslacion_no_admitida"
            continue
        common = target_mask.copy()
        for array in predictions.values():
            common &= np.isfinite(array)
        row["common_fraction"] = float(np.mean(common))
        if write_maps:
            diagnostic_image(row["event"], horizon, predictions, observed, common)
        if row["common_fraction"] < config["coverage_day_min"]:
            row["status"] = "cobertura_insuficiente"
            continue
        row["methods"] = {
            name: {**metrics(array, observed, common), **spatial(array, observed, common, config)}
            for name, array in predictions.items()
        }
        row["regional"] = {}
        for label, columns in (("oeste", stripes), ("este", ~stripes)):
            zone = common & columns[None, :]
            if zone.sum() >= config["min_regional_pixels"]:
                row["regional"][label] = {
                    name: metrics(array, observed, zone)["mae_k"] for name, array in predictions.items()
                }
    return output


def paired(good, baseline, config):
    flow = np.asarray([row["methods"]["flujo"]["mae_k"] for row in good])
    reference = np.asarray([row["methods"][baseline]["mae_k"] for row in good])
    difference = flow - reference
    rng = np.random.default_rng(config["seed"])
    indices = rng.integers(0, len(good), size=(config["bootstrap_trials"], len(good)))
    upper = np.quantile(np.mean(difference[indices], axis=1),
                        1 - config["alpha_family"] / (2 * len(config["horizons_min"])))
    ref_mean = np.mean(reference)
    gain = float(-np.mean(difference) / ref_mean) if ref_mean > 0 else None
    wins = int(np.sum(difference < 0))
    return {"gain_mae": gain, "wins": wins, "bootstrap_upper_k": float(upper),
            "median_delta_k": float(np.median(difference)),
            "worst_delta_k": float(np.max(difference)),
            "pass": bool(gain is not None and gain >= config["relative_mae_gain_min"]
                         and wins >= config["day_wins_min"] and upper < 0)}


def summary(rows, config):
    by_horizon = {}
    for horizon in config["horizons_min"]:
        cases = [row for row in rows if row["horizon_min"] == horizon]
        good = [row for row in cases if row["status"] == "ok"]
        result = {
            "attempts": len(cases), "days": len(good),
            "excluded": {state: sum(row["status"] == state for row in cases)
                         for state in sorted({row["status"] for row in cases} - {"ok"})},
            "accept_quantitative": False,
        }
        by_horizon[str(horizon)] = result
        if not good:
            continue
        cover = float(np.median([row["common_fraction"] for row in good]))
        result.update({
            "common_median": cover,
            "coverage_median_all_days": {
                name: float(np.median([row.get("coverage", {}).get(name, 0) for row in cases]))
                for name in METHODS
            },
            "simulated_lead_min_range": [round(float(x), 3) for x in (
                min(row["margen_simulado_s"] for row in good) / 60,
                max(row["margen_simulado_s"] for row in good) / 60)],
            "methods": {name: {metric: float(np.mean([row["methods"][name][metric] for row in good]))
                               for metric in ("mae_k", "rmse_k")} for name in METHODS},
            "paired": {name: paired(good, name, config) for name in METHODS[1:]},
        })
        regional = {}
        for label in ("oeste", "este"):
            samples = [row["regional"][label] for row in good if label in row["regional"]]
            averages = {name: float(np.mean([sample[name] for sample in samples])) for name in METHODS} if samples else {}
            regional[label] = {"days": len(samples), "mae_k": averages,
                               "pass": len(samples) >= config["min_regional_days"]
                               and averages["flujo"] <= min(averages[name] for name in METHODS[1:]) + config["regional_loss_k"]}
        fss = [row for row in good if all(row["methods"][name]["fss_9"] is not None for name in METHODS)]
        fss_mean = {name: float(np.mean([row["methods"][name]["fss_9"] for row in fss])) for name in METHODS} if fss else {}
        gates = {
            "dias": len(good) >= config["independent_days_min"],
            "cobertura": cover >= config["coverage_median_min"],
            "contra_persistencia": result["paired"]["persistencia"]["pass"],
            "contra_traslacion": result["paired"]["traslacion"]["pass"],
            "degradacion_maxima": result["paired"]["persistencia"]["worst_delta_k"] <= config["worst_day_loss_persistence_k"],
            "estratos": all(zone["pass"] for zone in regional.values()),
            "fss_18_km": len(fss) >= config["min_fss_days"]
            and fss_mean["flujo"] >= max(fss_mean[name] for name in METHODS[1:]) - config["fss_loss_min_scale9"],
        }
        result.update({"gates": gates, "regional": regional, "fss": {"days": len(fss), "by_method": fss_mean},
                       "accept_quantitative": all(gates.values())})
    return by_horizon


def table_csv(rows):
    fields = ["event", "horizon_min", "status", "margen_simulado_s", "escenario_ir", "common_fraction"]
    metrics_columns = ["mae_k", "rmse_k", "pearson", "csi_frio", "fss_3", "fss_9", "centroid_km"]
    names = [f"{method}_{metric}" for method in METHODS for metric in ["coverage", *metrics_columns]]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields + names)
    writer.writeheader()
    for row in rows:
        values = {key: row.get(key) for key in fields}
        for name in METHODS:
            values[f"{name}_coverage"] = row.get("coverage", {}).get(name)
            for key in metrics_columns:
                values[f"{name}_{key}"] = row.get("methods", {}).get(name, {}).get(key)
        writer.writerow(values)
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-maps", action="store_true")
    args = parser.parse_args()
    configure_cpu()
    raw = PROTOCOL.read_bytes()
    config = json.loads(raw)
    for name, expected_hash in config["frozen_sha256"].items():
        if sha256((PROJECT / "tools" / name).read_bytes()).hexdigest() != expected_hash:
            raise ValueError("Motor diferente del preregistrado")
    catalog = json.loads((EVIDENCE / "Catalogo.json").read_text(encoding="utf-8"))
    contract_hash = sha256(raw).hexdigest()
    if catalog["protocol_sha256"] != contract_hash:
        raise ValueError("Inventario distinto del preregistrado")
    inputs = [{key: event[key] for key in ("id", "anchor", "reason")} for event in catalog["events"]]
    if inputs != config["events"]:
        raise ValueError("Selección distinta de la preregistrada")
    rows = [row for event in catalog["events"] for row in compare(event, config, not args.no_maps)]
    report = {"protocol_sha256": contract_hash, "summary": summary(rows, config), "cases": rows}
    atomic_write(EVIDENCE / "Resultados.json", json.dumps(report, indent=2, allow_nan=False).encode())
    atomic_write(EVIDENCE / "Comparacion.csv", table_csv(rows).encode())
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
