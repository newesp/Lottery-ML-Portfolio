from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from lottery_ml.data.contracts import DrawRecord
from lottery_ml.experiments.candidates import (
    CandidateProtocol,
    evaluate_candidate,
    load_protocol,
)
from lottery_ml.experiments.rolling import RollingProtocol, verify_entry
from lottery_ml.forward import comparison
from lottery_ml.forward.comparison import (
    compare,
    forward_report,
    register_plan,
    register_prediction,
)
from lottery_ml.forward.predict import scoring_code_hash
from lottery_ml.forward.schedule import TAIPEI, next_draw_date

ROOT = Path(__file__).resolve().parents[2]


def _synthetic_draws(count: int, *, start: date = date(2016, 1, 4)) -> list[DrawRecord]:
    draws: list[DrawRecord] = []
    day = start
    for i in range(count):
        nums = sorted(((i * 5 + offset * 7) % 38) + 1 for offset in range(6))
        while len(set(nums)) < 6:
            for candidate in range(1, 39):
                if candidate not in nums:
                    nums.append(candidate)
                    nums = sorted(set(nums))[:6]
                    break
        area2 = (i * 3) % 8 + 1
        draws.append(DrawRecord(day.isoformat(), day, tuple(nums), area2))
        day = next_draw_date(day)
    return draws


def _write_candidate_configs(
    root: Path,
    version: str = "rolling-test-lr",
    *,
    training_years: int | str = 3,
    shrinkage_alpha: float | dict[str, float] = 0.85,
) -> None:
    (root / "configs/features").mkdir(parents=True, exist_ok=True)
    (root / "configs/experiments").mkdir(parents=True, exist_ok=True)
    (root / "configs/features/v1.json").write_bytes(
        (ROOT / "configs/features/v1.json").read_bytes()
    )
    (root / "configs/experiments/selection-v1.json").write_bytes(
        (ROOT / "configs/experiments/selection-v1.json").read_bytes()
    )
    (root / "configs/experiments/rolling-v2.json").write_bytes(
        (ROOT / "configs/experiments/rolling-v2.json").read_bytes()
    )
    dev_rel = root / "artifacts/experiments/development-v1.json"
    dev_rel.parent.mkdir(parents=True, exist_ok=True)
    dev_rel.write_bytes((ROOT / "artifacts/experiments/development-v1.json").read_bytes())

    selection_path = root / "configs/experiments/selection-test-lr.json"
    selection_path.write_text(
        json.dumps(
            {
                "schema_version": "2.0.0",
                "selection_id": "selection-test-lr",
                "holdout_start": "2024-01-01",
                "selection_metric": "walk_forward_screening",
                "bootstrap_resamples": 200,
                "bootstrap_seed": 2026,
                "areas": {
                    "area1": {
                        "model": "logistic_regression",
                        "feature_set": "frequency",
                        "config_id": "lr-c0.1",
                        "parameters": {"config_id": "lr-c0.1", "C": 0.1},
                        "seeds": [17],
                    },
                    "area2": {
                        "model": "logistic_regression",
                        "feature_set": "frequency_gap",
                        "config_id": "lr-c0.1",
                        "parameters": {"config_id": "lr-c0.1", "C": 0.1},
                        "seeds": [17],
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    protocol_path = root / f"configs/experiments/{version}.json"
    protocol_path.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "protocol_id": version,
                "hypothesis": "L2 logistic regression with uniform shrinkage reduces Brier score.",
                "training_years": training_years,
                "min_train_draws": 50,
                "report_years": 1,
                "selection": "configs/experiments/selection-test-lr.json",
                "features": "configs/features/v1.json",
                "rank_weights": [0.4, 0.6],
                "frequency_source": "ewm_rate_10",
                "projection": "capped-simplex",
                "shrinkage_alpha": shrinkage_alpha,
            }
        ),
        encoding="utf-8",
    )


def test_frozen_v1_and_v2_hashes_unchanged() -> None:
    assert (
        scoring_code_hash()
        == "f2e68d77ae65dcdafc84b3edafd0919c11304e602bb0451430d35b68e011ac0e"
    )
    entry_path = ROOT / "artifacts/forward/v2/entries/rolling-v2/2026-11-30.json"
    entry = json.loads(entry_path.read_bytes())
    protocol = RollingProtocol(ROOT, "rolling-v2")
    for key, value in protocol.identity.items():
        assert entry[key] == value


def test_candidate_protocol_predict_register_verify_and_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    draws = _synthetic_draws(420, start=date(2020, 1, 2))
    history = draws[:-2]
    target = draws[-2].draw_date
    clock = datetime.combine(draws[-3].draw_date + timedelta(days=1), datetime.min.time(), TAIPEI)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return clock

    monkeypatch.setattr(comparison, "datetime", Clock)

    for version, years, alpha in (
        ("rolling-test-3y", 3, {"area1": 0.9, "area2": 0.8}),
        ("rolling-test-all", "all", 0.75),
    ):
        _write_candidate_configs(tmp_path, version, training_years=years, shrinkage_alpha=alpha)
        loaded = load_protocol(tmp_path, version)
        assert isinstance(loaded, CandidateProtocol)
        assert register_prediction(tmp_path, history, loaded) == "created"
        entry_path = tmp_path / "artifacts/forward/v2/entries" / version / f"{target}.json"
        entry = json.loads(entry_path.read_bytes())
        for area, k in (("area1", 6), ("area2", 1)):
            adjusted = entry["areas"][area]["scores"]["adjusted"]
            assert abs(sum(adjusted) - k) < 1e-9
            assert all(0.0 <= p <= 1.0 for p in adjusted)
        verify_entry(tmp_path, draws, entry)

    report = forward_report(tmp_path, draws)
    assert len(report["entries"]) == 2
    assert all(item["status"] == "resolved" for item in report["entries"])
    assert all(item["input_data_changed"] is False for item in report["entries"])


def test_register_plan_anchors_to_existing_producer_environment(tmp_path: Path) -> None:
    for rel in (
        "configs/experiments/selection-v1.json",
        "configs/experiments/rolling-v2.json",
        "configs/features/v1.json",
        "artifacts/experiments/development-v1.json",
        "artifacts/forward/ledger.jsonl",
        "artifacts/forward/v2/entries/rolling-v2/2026-11-30.json",
    ):
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((ROOT / rel).read_bytes())

    plan_id = register_plan(
        root=tmp_path,
        name="env-anchor-check",
        area="area1",
        metric="hits",
        incumbent="forward-v1/model",
        candidate="rolling-v2/historical_frequency",
        first=date(2099, 1, 5),
        count=2,
        margin=0.0,
        now=datetime(2099, 1, 1, 12, 0, tzinfo=TAIPEI),
    )
    plan = json.loads((tmp_path / f"artifacts/forward/v2/plans/{plan_id}.json").read_bytes())
    v1_last = json.loads(
        (tmp_path / "artifacts/forward/ledger.jsonl").read_bytes().splitlines()[-1]
    )
    v2_entry = json.loads(
        (tmp_path / "artifacts/forward/v2/entries/rolling-v2/2026-11-30.json").read_bytes()
    )
    assert plan["environments"]["forward-v1"] == v1_last["environment"]
    assert plan["environments"]["rolling-v2"] == v2_entry["environment"]

    # Matching synthetic entries using the producer environment must produce zero drift
    d0 = date(2099, 1, 1)
    d1 = date(2099, 1, 5)
    d2 = date(2099, 1, 8)
    draws = [
        DrawRecord(d0.isoformat(), d0, (1, 2, 3, 4, 5, 6), 1),
        DrawRecord(d1.isoformat(), d1, (1, 2, 3, 4, 5, 6), 1),
        DrawRecord(d2.isoformat(), d2, (1, 2, 3, 4, 5, 6), 1),
    ]
    entries: dict[tuple[str, str], dict[str, object]] = {}
    for target_draw, prev_draw in ((d1, d0), (d2, d1)):
        for version, picks, env in (
            ("forward-v1", [1, 2, 3, 4, 5, 6], v1_last["environment"]),
            ("rolling-v2", [1, 2, 3, 4, 5, 6], v2_entry["environment"]),
        ):
            entries[(target_draw.isoformat(), version)] = {
                "target": target_draw.isoformat(),
                "version": version,
                "kind": "forward",
                "cutoff_draw_id": prev_draw.isoformat(),
                "generated_at": f"{target_draw.isoformat()}T12:00:00+08:00",
                "environment": env,
                **plan["identities"][version],
                "areas": {"area1": {"picks": {"model": picks, "historical_frequency": picks}}},
            }
    result = compare(plan, entries, draws)
    assert result["environment_changes"] == []
    assert len(result["included"]) == 2


def test_evaluate_candidate_splits_and_trial_recording(tmp_path: Path) -> None:
    _write_candidate_configs(tmp_path, "rolling-test-eval", training_years=3, shrinkage_alpha=0.8)
    # 9 years of twice-weekly draws (~940 draws) gives rolling-v2 its 8-year window.
    draws = _synthetic_draws(940, start=date(2016, 1, 4))
    as_of = draws[-1].draw_date

    first_report = evaluate_candidate(
        tmp_path,
        draws,
        "rolling-test-eval",
        as_of,
        screening_years=1,
        recent_years=1,
        limit=4,
        record_trial=True,
        min_split_draws=2,
    )
    assert first_report["effective_trials"] == 1
    assert first_report["mean_draw_seconds"] > 0.0
    assert first_report["counts"]["combined"] == 4
    assert first_report["counts"]["screening"] == 2
    assert first_report["counts"]["recent"] == 2

    second_report = evaluate_candidate(
        tmp_path,
        draws,
        "rolling-test-eval",
        as_of,
        screening_years=1,
        recent_years=1,
        limit=4,
        record_trial=True,
        min_split_draws=2,
    )
    assert second_report["effective_trials"] == 2
    assert second_report["bonferroni_alpha"] == pytest.approx(0.025)

    ci95 = second_report["gates"]["area1"]["hits"]["ci95_vs_v1_model"]
    ci_bonf = second_report["gates"]["area1"]["hits"]["ci_bonferroni_vs_v1_model"]
    assert (ci_bonf["upper"] - ci_bonf["lower"]) >= (ci95["upper"] - ci95["lower"]) - 1e-12

    trials_lines = (
        (tmp_path / "artifacts/research/trials.jsonl")
        .read_text(encoding="utf-8")
        .strip()
        .splitlines()
    )
    assert len(trials_lines) == 2
    assert json.loads(trials_lines[0])["trial_index"] == 1
    assert json.loads(trials_lines[1])["trial_index"] == 2
