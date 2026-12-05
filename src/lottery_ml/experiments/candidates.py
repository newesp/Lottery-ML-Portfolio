"""Declarative candidate protocols and two-stage anti-overfitting evaluator."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime
from inspect import getsource
from pathlib import Path
from statistics import mean
from typing import cast

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from lottery_ml.data.contracts import DrawRecord
from lottery_ml.data.storage import serialize_draws
from lottery_ml.evaluation.metrics import AreaName
from lottery_ml.evaluation.ranking import top_k_numbers
from lottery_ml.experiments.artifacts import write_json_artifact
from lottery_ml.experiments.config import FeatureConfig, load_feature_config
from lottery_ml.experiments.holdout import (
    AreaSelection,
    SelectionError,
    SelectionProtocol,
    load_selection,
)
from lottery_ml.experiments.rolling import (
    AREAS,
    Record,
    RollingProtocol,
    digest,
    hit_counts,
    project,
    years_before,
)
from lottery_ml.features.builder import build_candidate_rows, build_next_draw_rows
from lottery_ml.features.schema import feature_columns
from lottery_ml.forward.ledger import get_environment
from lottery_ml.forward.predict import rank_fusion_picks, score_candidates, scoring_code_hash
from lottery_ml.forward.schedule import TAIPEI
from lottery_ml.models.pipelines import build_estimator

_ALLOWED_MODELS = frozenset({"logistic_regression", "random_forest", "lightgbm"})
_ALLOWED_FEATURE_SETS = frozenset({"frequency", "frequency_gap", "temporal_context", "full"})
_FREQ_SOURCE_RE = re.compile(r"^(lifetime_rate|rolling_rate_\d+|ewm_rate_\d+)$")
_PROTOCOL_ID_RE = re.compile(r"rolling-[a-z0-9-]+")


def _require_non_empty_str(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SelectionError(f"{name} must be a non-empty string")
    return value


def _require_int(value: object, name: str, *, minimum: int | None = None) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise SelectionError(f"{name} must be an integer")
    if minimum is not None and value < minimum:
        raise SelectionError(f"{name} must be >= {minimum}")
    return value


def _require_finite_float(
    value: object,
    name: str,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be numeric")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    if minimum is not None and number < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise ValueError(f"{name} must be <= {maximum}")
    return number


def load_candidate_selection(path: Path, root: Path) -> SelectionProtocol:
    """Load either a frozen v1.0.0 selection or a declarative v2.0.0 candidate selection."""
    try:
        payload: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise SelectionError(f"cannot read selection protocol {path}: {error}") from error
    if not isinstance(payload, dict):
        raise SelectionError("selection protocol must be an object")
    raw = cast(dict[str, object], payload)
    schema_version = raw.get("schema_version")
    if schema_version == "1.0.0":
        return load_selection(path, root)
    if schema_version != "2.0.0":
        raise SelectionError(f"unsupported selection schema_version: {schema_version!r}")

    selection_id = _require_non_empty_str(raw.get("selection_id"), "selection_id")
    bootstrap_resamples = _require_int(
        raw.get("bootstrap_resamples", 10000), "bootstrap_resamples", minimum=100
    )
    bootstrap_seed = _require_int(raw.get("bootstrap_seed", 2026), "bootstrap_seed")
    holdout_raw = _require_non_empty_str(raw.get("holdout_start", "2024-01-01"), "holdout_start")
    try:
        holdout_start = date.fromisoformat(holdout_raw)
    except ValueError as error:
        raise SelectionError("invalid holdout_start") from error
    selection_metric = _require_non_empty_str(
        raw.get("selection_metric", "walk_forward_screening"), "selection_metric"
    )

    areas_raw = raw.get("areas")
    if not isinstance(areas_raw, dict) or set(areas_raw) != {"area1", "area2"}:
        raise SelectionError("selection requires area1 and area2")
    areas: dict[AreaName, AreaSelection] = {}
    area_names: tuple[AreaName, ...] = ("area1", "area2")
    for area_name in area_names:
        area_obj = areas_raw[area_name]
        if not isinstance(area_obj, dict):
            raise SelectionError(f"invalid selection for {area_name}")
        item = cast(dict[str, object], area_obj)
        model = _require_non_empty_str(item.get("model"), f"{area_name}.model")
        if model not in _ALLOWED_MODELS:
            raise SelectionError(f"unsupported model for {area_name}: {model}")
        feature_set = _require_non_empty_str(item.get("feature_set"), f"{area_name}.feature_set")
        if feature_set not in _ALLOWED_FEATURE_SETS:
            raise SelectionError(f"unsupported feature_set for {area_name}: {feature_set}")
        config_id = _require_non_empty_str(item.get("config_id"), f"{area_name}.config_id")
        parameters = item.get("parameters")
        seeds_raw = item.get("seeds")
        if not isinstance(parameters, dict) or not all(isinstance(k, str) for k in parameters):
            raise SelectionError(f"invalid parameters for {area_name}")
        if (
            not isinstance(seeds_raw, list)
            or not seeds_raw
            or not all(isinstance(seed, int) and not isinstance(seed, bool) for seed in seeds_raw)
        ):
            raise SelectionError(f"invalid seeds for {area_name}")
        seeds = tuple(cast(list[int], seeds_raw))
        typed_params = cast(dict[str, object], parameters)
        build_estimator(model, typed_params, seeds[0])
        areas[area_name] = AreaSelection(
            model=model,
            feature_set=feature_set,
            config_id=config_id,
            parameters=typed_params,
            seeds=seeds,
        )

    return SelectionProtocol(
        selection_id=selection_id,
        development_artifact=path,
        development_artifact_sha256=digest(path.read_bytes()),
        holdout_start=holdout_start,
        selection_metric=selection_metric,
        bootstrap_resamples=bootstrap_resamples,
        bootstrap_seed=bootstrap_seed,
        areas=areas,
    )


def _parse_shrinkage(raw: object) -> dict[str, float]:
    if raw is None:
        return {"area1": 0.0, "area2": 0.0}
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        alpha = _require_finite_float(raw, "shrinkage_alpha", minimum=0.0, maximum=1.0)
        return {"area1": alpha, "area2": alpha}
    if isinstance(raw, dict) and set(raw) == {"area1", "area2"}:
        return {
            area: _require_finite_float(
                raw[area], f"shrinkage_alpha.{area}", minimum=0.0, maximum=1.0
            )
            for area in ("area1", "area2")
        }
    raise ValueError("shrinkage_alpha must be a float in [0, 1] or {area1, area2} mapping")


class CandidateProtocol:
    """Declarative schema_version=2 rolling/candidate protocol."""

    def __init__(self, root: Path, version: str) -> None:
        if not _PROTOCOL_ID_RE.fullmatch(version) or version == "rolling-v2":
            raise ValueError(f"invalid candidate protocol id: {version}")
        self.version = version
        config_file = root / "configs/experiments" / f"{version}.json"
        cfg = json.loads(config_file.read_bytes())
        if not isinstance(cfg, dict):
            raise ValueError("candidate protocol config must be an object")
        schema_version = cfg.get("schema_version")
        if schema_version != 2 or isinstance(schema_version, bool):
            raise ValueError("candidate protocol requires schema_version == 2")
        if cfg.get("protocol_id") != version:
            raise ValueError("protocol_id must match config filename")
        hypothesis = cfg.get("hypothesis")
        if not isinstance(hypothesis, str) or not hypothesis.strip():
            raise ValueError("candidate protocol requires a non-empty hypothesis")
        self.hypothesis = hypothesis.strip()

        training_years = cfg.get("training_years")
        if training_years == "all":
            self.training_years: int | str = "all"
        elif (
            isinstance(training_years, int)
            and not isinstance(training_years, bool)
            and 1 <= training_years <= 20
        ):
            self.training_years = training_years
        else:
            raise ValueError("training_years must be an integer in 1..20 or 'all'")

        min_train_draws = cfg.get("min_train_draws", 200)
        if (
            not isinstance(min_train_draws, int)
            or isinstance(min_train_draws, bool)
            or min_train_draws < 50
        ):
            raise ValueError("min_train_draws must be an integer >= 50")
        self.min_train_draws = min_train_draws

        report_years = cfg.get("report_years", 1)
        if not isinstance(report_years, int) or isinstance(report_years, bool) or report_years < 1:
            raise ValueError("report_years must be an integer >= 1")
        self.report_years = report_years

        selection_rel = cfg.get("selection")
        features_rel = cfg.get("features")
        if not isinstance(selection_rel, str) or not isinstance(features_rel, str):
            raise ValueError("selection and features paths must be strings")
        selection_file = root / selection_rel
        feature_file = root / features_rel
        self.selection: SelectionProtocol = load_candidate_selection(selection_file, root)
        self.features: FeatureConfig = load_feature_config(feature_file)

        rank_weights = cfg.get("rank_weights")
        if not isinstance(rank_weights, list) or len(rank_weights) != 2:
            raise ValueError("rank_weights must be a 2-element list")
        w_model = _require_finite_float(rank_weights[0], "rank_weights[0]", minimum=0.0)
        w_freq = _require_finite_float(rank_weights[1], "rank_weights[1]", minimum=0.0)
        if w_model + w_freq <= 0.0:
            raise ValueError("rank_weights must sum to a positive value")
        self.rank_weights = (w_model, w_freq)

        frequency_source = cfg.get("frequency_source", "lifetime_rate")
        if not isinstance(frequency_source, str) or not _FREQ_SOURCE_RE.fullmatch(
            frequency_source
        ):
            raise ValueError(f"invalid frequency_source: {frequency_source!r}")
        if frequency_source not in feature_columns("full", self.features):
            raise ValueError(
                f"frequency_source {frequency_source!r} is missing from feature config"
            )
        self.frequency_source = frequency_source

        projection = cfg.get("projection")
        if projection not in ("capped-simplex", "uniform"):
            raise ValueError(f"unsupported projection: {projection!r}")
        self.projection = cast(str, projection)
        self.shrinkage_alpha = _parse_shrinkage(cfg.get("shrinkage_alpha"))

        self.environment = get_environment()
        code = hashlib.sha256(scoring_code_hash().encode())
        for fn in (project, years_before, self.window, self.predict):
            code.update(getsource(fn).encode())
        self.definition: Record = {
            "protocol": cfg,
            "selection": json.loads(selection_file.read_bytes()),
            "features": json.loads(feature_file.read_bytes()),
        }
        self.identity: dict[str, str] = {
            "protocol_sha256": digest(config_file.read_bytes()),
            "feature_config_sha256": digest(feature_file.read_bytes()),
            "selection_sha256": digest(selection_file.read_bytes()),
            "code_sha256": code.hexdigest(),
        }

    def window(self, history: list[DrawRecord], target: date) -> list[DrawRecord]:
        if self.training_years == "all":
            eligible = [draw for draw in history if draw.draw_date < target]
            return eligible if len(eligible) >= self.min_train_draws else []
        start = years_before(target, int(self.training_years))
        if not history or history[0].draw_date > start:
            return []
        return [draw for draw in history if start <= draw.draw_date < target]

    def predict(
        self,
        history: list[DrawRecord],
        target: date,
        version: str,
        frames: tuple[pd.DataFrame, pd.DataFrame] | None = None,
    ) -> Record:
        if not history or history[-1].draw_date >= target or version != self.version:
            raise ValueError("invalid prediction history or version")
        if frames is None:
            frames = (
                build_candidate_rows(history, self.features),
                build_next_draw_rows(history, target, target.isoformat(), self.features),
            )
        next_frame = frames[1]
        areas: Record = {}
        w_model, w_freq = self.rank_weights
        for area, (numbers, raw, _) in score_candidates(
            *frames, self.selection, self.features
        ).items():
            size, k = AREAS[area]
            area_next = next_frame.loc[next_frame["area"] == area]
            frequency = [float(s) for s in area_next[self.frequency_source].tolist()]
            picks = {
                "model": top_k_numbers(numbers, raw, k),
                "historical_frequency": top_k_numbers(numbers, frequency, k),
            }
            ranks = (
                w_model * pd.Series(raw).rank(ascending=False)
                + w_freq * pd.Series(frequency).rank(ascending=False)
            )
            picks["mixed"] = top_k_numbers(numbers, (-ranks).tolist(), k)
            if self.projection == "uniform":
                adjusted = [k / size] * size
            else:
                projected = project(raw, k)
                alpha = self.shrinkage_alpha[area]
                uniform_p = k / size
                adjusted = [(1.0 - alpha) * p + alpha * uniform_p for p in projected]
            areas[area] = {"picks": picks, "scores": {"raw": raw, "adjusted": adjusted}}
        return {
            "version": version,
            "target": target.isoformat(),
            "train_first": history[0].draw_date.isoformat(),
            "train_last": history[-1].draw_date.isoformat(),
            "train_count": len(history),
            "input_sha256": digest(serialize_draws(history)),
            "areas": areas,
        }


def load_protocol(root: Path, version: str = "rolling-v2") -> RollingProtocol | CandidateProtocol:
    """Load either the frozen v2 protocol or a declarative v2 candidate protocol."""
    if not _PROTOCOL_ID_RE.fullmatch(version):
        raise ValueError(f"invalid rolling protocol id: {version}")
    config_file = root / "configs/experiments" / f"{version}.json"
    cfg = json.loads(config_file.read_bytes())
    schema_version = cfg.get("schema_version", 1) if isinstance(cfg, dict) else 1
    if version == "rolling-v2" or schema_version == 1:
        return RollingProtocol(root, version)
    if schema_version == 2:
        return CandidateProtocol(root, version)
    raise ValueError(f"unsupported rolling protocol schema for {version}")


def paired_interval_with_alpha(
    left: NDArray[np.float64],
    right: NDArray[np.float64],
    *,
    alpha: float = 0.05,
    resamples: int = 10_000,
    seed: int = 2026,
) -> dict[str, float]:
    """Compute paired mean difference (left - right) and two-sided bootstrap interval."""
    left_arr = np.asarray(left, dtype=float)
    right_arr = np.asarray(right, dtype=float)
    if left_arr.ndim != 1 or right_arr.ndim != 1 or len(left_arr) != len(right_arr):
        raise ValueError("paired bootstrap inputs must be equal-length vectors")
    if not len(left_arr) or resamples <= 0 or not 0.0 < alpha < 1.0:
        raise ValueError("invalid observations, resamples, or alpha")
    if not np.isfinite(left_arr).all() or not np.isfinite(right_arr).all():
        raise ValueError("paired bootstrap values must be finite")
    differences = left_arr - right_arr
    rng = np.random.default_rng(seed)
    sampled = np.empty(resamples, dtype=float)
    chunk = 1000
    for start in range(0, resamples, chunk):
        size = min(chunk, resamples - start)
        indices = rng.integers(0, len(differences), size=(size, len(differences)))
        sampled[start : start + size] = differences[indices].mean(axis=1)
    lower, upper = np.quantile(sampled, [alpha / 2.0, 1.0 - alpha / 2.0])
    return {
        "estimate": float(differences.mean()),
        "lower": float(lower),
        "upper": float(upper),
        "alpha": float(alpha),
    }


def _draw_brier_series(
    rows: list[Record], version: str, area: str, kind: str
) -> NDArray[np.float64]:
    size, k = AREAS[area]
    values: list[float] = []
    for row in rows:
        actual = row["actual"][area]
        winners = set(actual if isinstance(actual, (tuple, list)) else [actual])
        if kind == "uniform":
            scores = [k / size] * size
        else:
            scores = row["predictions"][version]["areas"][area]["scores"][kind]
        values.append(float(mean((p - (n in winners)) ** 2 for n, p in enumerate(scores, 1))))
    return np.asarray(values, dtype=float)


def _draw_hits_series(
    rows: list[Record], version: str, area: str, method: str
) -> NDArray[np.float64]:
    return np.asarray([float(row["hits"][version][area][method]) for row in rows], dtype=float)


def _count_existing_trials(trials_path: Path) -> int:
    if not trials_path.exists():
        return 0
    return sum(1 for line in trials_path.read_text(encoding="utf-8").splitlines() if line.strip())


def _split_summary(
    rows: list[Record],
    cand_version: str,
    area: str,
    hits_method: str,
    brier_method: str,
) -> Record:
    cand_hits = _draw_hits_series(rows, cand_version, area, hits_method)
    v1_hits = _draw_hits_series(rows, "forward-v1", area, "model")
    v2_hf_hits = _draw_hits_series(rows, "rolling-v2", area, "historical_frequency")

    cand_brier = _draw_brier_series(rows, cand_version, area, brier_method)
    v1_brier = _draw_brier_series(rows, "forward-v1", area, "raw")
    v2_brier = _draw_brier_series(rows, "rolling-v2", area, "adjusted")
    uniform_brier = _draw_brier_series(rows, cand_version, area, "uniform")

    return {
        "draw_count": len(rows),
        "hits": {
            "candidate_mean": float(cand_hits.mean()),
            "v1_model_mean": float(v1_hits.mean()),
            "v2_hf_mean": float(v2_hf_hits.mean()),
            "diff_vs_v1_model": float((cand_hits - v1_hits).mean()),
            "diff_vs_v2_hf": float((cand_hits - v2_hf_hits).mean()),
        },
        "brier": {
            "candidate_mean": float(cand_brier.mean()),
            "v1_raw_mean": float(v1_brier.mean()),
            "v2_adjusted_mean": float(v2_brier.mean()),
            "uniform_mean": float(uniform_brier.mean()),
            "reduction_vs_v1_raw": float((v1_brier - cand_brier).mean()),
            "reduction_vs_v2_adjusted": float((v2_brier - cand_brier).mean()),
            "vs_uniform": float((cand_brier - uniform_brier).mean()),
        },
    }


def _select_screening_methods(
    screening: list[Record], cand_version: str, area: str
) -> tuple[str, str]:
    hits_order = ("historical_frequency", "mixed", "model")
    hits_scores = {
        m: float(_draw_hits_series(screening, cand_version, area, m).mean()) for m in hits_order
    }
    best_hits = max(hits_order, key=lambda m: hits_scores[m])

    brier_order = ("adjusted", "raw")
    brier_scores = {
        m: float(_draw_brier_series(screening, cand_version, area, m).mean()) for m in brier_order
    }
    best_brier = min(brier_order, key=lambda m: brier_scores[m])
    return best_hits, best_brier


def _run_window_prediction_task(
    root_str: str,
    version: str,
    training: list[DrawRecord],
    target: date,
) -> tuple[Record, float]:
    proto = load_protocol(Path(root_str), version)
    t0 = time.perf_counter()
    prediction = proto.predict(training, target, version)
    elapsed = time.perf_counter() - t0
    return prediction, elapsed


def evaluate_candidate(
    root: Path,
    draws: list[DrawRecord],
    version: str,
    as_of: date,
    *,
    screening_years: int = 1,
    recent_years: int = 1,
    limit: int | None = None,
    num_trials: int | None = None,
    record_trial: bool = False,
    min_split_draws: int = 20,
    max_draw_seconds: float = 45.0,
) -> Record:
    """Evaluate a candidate protocol across chronological screening and recent splits."""
    if screening_years < 1 or recent_years < 1:
        raise ValueError("screening_years and recent_years must be >= 1")
    if limit is not None and limit <= 0:
        raise ValueError("limit must be positive")
    if num_trials is not None and num_trials < 1:
        raise ValueError("num_trials must be >= 1")

    base_v2 = RollingProtocol(root, "rolling-v2")
    candidate = CandidateProtocol(root, version)
    history = [d for d in draws if d.draw_date <= as_of]
    eval_start = years_before(as_of, screening_years + recent_years)
    recent_start = years_before(as_of, recent_years)
    targets = [i for i, d in enumerate(history) if eval_start <= d.draw_date]
    selected = targets[-limit:] if limit else targets

    cache = root / ".rolling-cache"
    frame: pd.DataFrame | None = None
    cand_frame: pd.DataFrame | None = None
    skipped: list[str] = []
    uncached_durations: list[float] = []
    uncached_probes: list[tuple[list[DrawRecord], date]] = []

    eligible_targets: list[tuple[int, DrawRecord, list[DrawRecord], list[DrawRecord]]] = []
    per_target_predictions: dict[int, Record] = {}
    window_misses: list[tuple[int, str, list[DrawRecord], date, Path]] = []

    for i in selected:
        actual = history[i]
        previous = history[:i]
        v2_window = base_v2.window(previous, actual.draw_date)
        cand_window = candidate.window(previous, actual.draw_date)
        if not v2_window or not cand_window:
            skipped.append(actual.draw_id)
            continue
        eligible_targets.append((i, actual, previous, cand_window))
        per_target_predictions[i] = {}

        for proto_version, proto_obj, training in (
            ("forward-v1", base_v2, previous),
            ("rolling-v2", base_v2, v2_window),
            (version, candidate, cand_window),
        ):
            key = digest(
                json.dumps(
                    [
                        proto_obj.identity,
                        proto_obj.environment,
                        proto_version,
                        actual.draw_date.isoformat(),
                        digest(serialize_draws(training)),
                    ],
                    sort_keys=True,
                ).encode()
            )
            cache_path = cache / f"{key}.json"
            if cache_path.exists():
                prediction = json.loads(cache_path.read_bytes())
                if proto_version == "forward-v1" and any(
                    "mixed" not in prediction["areas"][area]["picks"] for area in AREAS
                ):
                    if frame is None:
                        frame = build_candidate_rows(history, base_v2.features)
                    next_rows = frame.iloc[i * 46 : (i + 1) * 46]
                    for area, (_, k) in AREAS.items():
                        area_rows = next_rows.loc[next_rows["area"] == area]
                        numbers = [int(n) for n in area_rows["number"].tolist()]
                        frequencies = [float(s) for s in area_rows["lifetime_rate"].tolist()]
                        raw = [float(s) for s in prediction["areas"][area]["scores"]["raw"]]
                        prediction["areas"][area]["picks"]["mixed"] = list(
                            rank_fusion_picks(numbers, raw, frequencies, k)
                        )
                    write_json_artifact(cache_path, prediction)
                per_target_predictions[i][proto_version] = prediction
            elif proto_version == "forward-v1":
                if frame is None:
                    frame = build_candidate_rows(history, base_v2.features)
                frames = (frame.iloc[: i * 46], frame.iloc[i * 46 : (i + 1) * 46])
                prediction = base_v2.predict(training, actual.draw_date, proto_version, frames)
                if any("mixed" not in prediction["areas"][area]["picks"] for area in AREAS):
                    next_rows = frames[1]
                    for area, (_, k) in AREAS.items():
                        area_rows = next_rows.loc[next_rows["area"] == area]
                        numbers = [int(n) for n in area_rows["number"].tolist()]
                        frequencies = [float(s) for s in area_rows["lifetime_rate"].tolist()]
                        raw = [float(s) for s in prediction["areas"][area]["scores"]["raw"]]
                        prediction["areas"][area]["picks"]["mixed"] = list(
                            rank_fusion_picks(numbers, raw, frequencies, k)
                        )
                write_json_artifact(cache_path, prediction)
                per_target_predictions[i][proto_version] = prediction
            elif proto_version == version and candidate.training_years == "all":
                if cand_frame is None:
                    if candidate.features == base_v2.features:
                        if frame is None:
                            frame = build_candidate_rows(history, base_v2.features)
                        cand_frame = frame
                    else:
                        cand_frame = build_candidate_rows(history, candidate.features)
                frames = (cand_frame.iloc[: i * 46], cand_frame.iloc[i * 46 : (i + 1) * 46])
                t0 = time.perf_counter()
                prediction = candidate.predict(training, actual.draw_date, version, frames)
                uncached_durations.append(time.perf_counter() - t0)
                write_json_artifact(cache_path, prediction)
                per_target_predictions[i][proto_version] = prediction
            else:
                window_misses.append((i, proto_version, training, actual.draw_date, cache_path))

    if len(window_misses) >= 2:
        workers = min(4, os.cpu_count() or 1, len(window_misses))
        with ProcessPoolExecutor(max_workers=workers) as executor:
            futures = [
                (
                    idx,
                    proto_ver,
                    cache_path,
                    executor.submit(
                        _run_window_prediction_task,
                        str(root),
                        proto_ver,
                        training,
                        target_day,
                    ),
                )
                for idx, proto_ver, training, target_day, cache_path in window_misses
            ]
            for idx, proto_ver, cache_path, future in futures:
                prediction, elapsed = future.result()
                if not cache_path.exists():
                    write_json_artifact(cache_path, prediction)
                per_target_predictions[idx][proto_ver] = prediction
                if proto_ver == version:
                    uncached_durations.append(elapsed)
    else:
        for idx, proto_ver, training, target_day, cache_path in window_misses:
            prediction, elapsed = _run_window_prediction_task(
                str(root), proto_ver, training, target_day
            )
            if not cache_path.exists():
                write_json_artifact(cache_path, prediction)
            per_target_predictions[idx][proto_ver] = prediction
            if proto_ver == version:
                uncached_durations.append(elapsed)

    rows: list[Record] = []
    for i, actual, _, cand_window in eligible_targets:
        predictions = per_target_predictions[i]
        uncached_probes.append((cand_window, actual.draw_date))
        rows.append(
            {
                "actual": actual.to_dict(),
                "predictions": predictions,
                "hits": {v: hit_counts(p, actual) for v, p in predictions.items()},
            }
        )

    if not uncached_durations and uncached_probes:
        probe_window, probe_target = uncached_probes[-1]
        t0 = time.perf_counter()
        candidate.predict(probe_window, probe_target, version)
        uncached_durations.append(time.perf_counter() - t0)
    mean_draw_seconds = float(mean(uncached_durations)) if uncached_durations else 0.0

    recent_iso = recent_start.isoformat()
    screening_rows = [r for r in rows if r["actual"]["draw_date"] < recent_iso]
    recent_rows = [r for r in rows if r["actual"]["draw_date"] >= recent_iso]
    if not screening_rows and min_split_draws < 20 and len(rows) >= 2:
        midpoint = len(rows) // 2
        screening_rows = rows[:midpoint]
        recent_rows = rows[midpoint:]

    trials_path = root / "artifacts/research/trials.jsonl"
    existing_trials = _count_existing_trials(trials_path)
    effective_trials = num_trials if num_trials is not None else (existing_trials + 1)
    bonferroni_alpha = 0.05 / effective_trials

    gates: Record = {}
    splits_payload: Record = {}
    if screening_rows and recent_rows:
        for area in AREAS:
            hits_method, brier_method = _select_screening_methods(screening_rows, version, area)
            scr = _split_summary(screening_rows, version, area, hits_method, brier_method)
            rec = _split_summary(recent_rows, version, area, hits_method, brier_method)
            cmb = _split_summary(rows, version, area, hits_method, brier_method)
            splits_payload[area] = {"screening": scr, "recent": rec, "combined": cmb}

            cand_hits_all = _draw_hits_series(rows, version, area, hits_method)
            v1_hits_all = _draw_hits_series(rows, "forward-v1", area, "model")
            v2_hf_all = _draw_hits_series(rows, "rolling-v2", area, "historical_frequency")
            hits_ci95_v1 = paired_interval_with_alpha(cand_hits_all, v1_hits_all, alpha=0.05)
            hits_bonf_v1 = paired_interval_with_alpha(
                cand_hits_all, v1_hits_all, alpha=bonferroni_alpha
            )
            hits_ci95_v2 = paired_interval_with_alpha(cand_hits_all, v2_hf_all, alpha=0.05)

            cand_brier_all = _draw_brier_series(rows, version, area, brier_method)
            v1_brier_all = _draw_brier_series(rows, "forward-v1", area, "raw")
            v2_brier_all = _draw_brier_series(rows, "rolling-v2", area, "adjusted")
            brier_bonf_v1 = paired_interval_with_alpha(
                v1_brier_all, cand_brier_all, alpha=bonferroni_alpha
            )
            brier_bonf_v2 = paired_interval_with_alpha(
                v2_brier_all, cand_brier_all, alpha=bonferroni_alpha
            )

            sample_and_speed_ok = (
                len(screening_rows) >= min_split_draws
                and len(recent_rows) >= min_split_draws
                and mean_draw_seconds <= max_draw_seconds
            )
            hits_pass = (
                sample_and_speed_ok
                and scr["hits"]["diff_vs_v1_model"] > 0.0
                and rec["hits"]["diff_vs_v1_model"] > 0.0
                and scr["hits"]["diff_vs_v2_hf"] >= 0.0
                and rec["hits"]["diff_vs_v2_hf"] >= 0.0
                and cmb["hits"]["diff_vs_v2_hf"] > 0.0
                and hits_ci95_v1["lower"] >= 0.0
                and hits_bonf_v1["lower"] > -0.05
            )
            brier_pass = (
                sample_and_speed_ok
                and scr["brier"]["reduction_vs_v1_raw"] > 0.0
                and scr["brier"]["reduction_vs_v2_adjusted"] > 0.0
                and rec["brier"]["reduction_vs_v1_raw"] > 0.0
                and rec["brier"]["reduction_vs_v2_adjusted"] > 0.0
                and brier_bonf_v1["lower"] > 0.0
                and brier_bonf_v2["lower"] > 0.0
                and cmb["brier"]["vs_uniform"] <= 0.0005
            )
            gates[area] = {
                "hits": {
                    "selected_method": f"{version}/{hits_method}",
                    "pass": bool(hits_pass),
                    "ci95_vs_v1_model": hits_ci95_v1,
                    "ci_bonferroni_vs_v1_model": hits_bonf_v1,
                    "ci95_vs_v2_hf": hits_ci95_v2,
                },
                "brier": {
                    "selected_method": f"{version}/{brier_method}",
                    "pass": bool(brier_pass),
                    "ci_bonferroni_vs_v1_raw": brier_bonf_v1,
                    "ci_bonferroni_vs_v2_adjusted": brier_bonf_v2,
                },
            }
    else:
        for area in AREAS:
            gates[area] = {
                "hits": {"selected_method": None, "pass": False},
                "brier": {"selected_method": None, "pass": False},
            }

    qualified = any(
        bool(gates[area]["hits"]["pass"] or gates[area]["brier"]["pass"]) for area in AREAS
    )
    counts = {
        "screening": len(screening_rows),
        "recent": len(recent_rows),
        "combined": len(rows),
        "skipped": len(skipped),
    }
    data_through = history[-1].draw_date.isoformat() if history else None
    report: Record = {
        "schema_version": 1,
        "kind": "candidate_evaluation",
        "protocol_id": version,
        "hypothesis": candidate.hypothesis,
        "as_of": as_of.isoformat(),
        "eval_start": eval_start.isoformat(),
        "recent_start": recent_iso,
        "data_through": data_through,
        "effective_trials": effective_trials,
        "bonferroni_alpha": bonferroni_alpha,
        "mean_draw_seconds": mean_draw_seconds,
        "counts": counts,
        "skipped": skipped,
        "splits": splits_payload,
        "gates": gates,
        "qualified": qualified,
        "identity": candidate.identity,
        "environment": candidate.environment,
    }

    if record_trial:
        trials_path.parent.mkdir(parents=True, exist_ok=True)
        trial_entry = {
            "trial_index": effective_trials,
            "recorded_at": datetime.now(TAIPEI).isoformat(),
            "protocol_id": version,
            "hypothesis": candidate.hypothesis,
            "as_of": as_of.isoformat(),
            "data_through": data_through,
            "counts": counts,
            "mean_draw_seconds": mean_draw_seconds,
            "gates": gates,
            "qualified": qualified,
            "identity": candidate.identity,
        }
        with trials_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(trial_entry, ensure_ascii=False, sort_keys=True) + "\n")

    return report
