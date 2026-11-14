import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from kpi_engine import _evaluate_formula, _status, analyze  # noqa: E402


@pytest.fixture
def small_df():
    return pd.DataFrame({"revenue": [100.0, 200.0, 300.0], "orders": [1, 2, 3]})


class TestFormula:
    def test_aggregates(self, small_df):
        assert _evaluate_formula("sum(revenue)", small_df) == 600
        assert _evaluate_formula("mean(revenue)", small_df) == 200
        assert _evaluate_formula("min(orders)", small_df) == 1
        assert _evaluate_formula("max(orders)", small_df) == 3
        assert _evaluate_formula("count(orders)", small_df) == 3

    def test_arithmetic(self, small_df):
        assert _evaluate_formula("sum(revenue) / sum(orders)", small_df) == 100
        assert _evaluate_formula("(sum(revenue) - 100) * 2", small_df) == 1000

    def test_unknown_column_raises(self, small_df):
        with pytest.raises(ValueError, match="not found"):
            _evaluate_formula("sum(profit)", small_df)

    @pytest.mark.parametrize(
        "formula",
        [
            "__import__('os').system('echo hi')",
            "sum(revenue) + open('x')",
            "sum(revenue).real",
        ],
    )
    def test_rejects_code_injection(self, small_df, formula):
        with pytest.raises(ValueError, match="unsupported"):
            _evaluate_formula(formula, small_df)

    def test_divide_by_zero_is_nan(self):
        df = pd.DataFrame({"revenue": [10.0], "orders": [0]})
        assert np.isnan(_evaluate_formula("sum(revenue) / sum(orders)", df))


class TestStatus:
    HIGHER = {"direction": "higher_is_better", "warn_change_pct": -5, "alert_change_pct": -15}
    LOWER = {"direction": "lower_is_better", "warn_change_pct": 25, "alert_change_pct": 75}

    @pytest.mark.parametrize(
        "change,expected", [(10, "ok"), (-4.9, "ok"), (-5, "warn"), (-15, "alert"), (-40, "alert")]
    )
    def test_higher_is_better(self, change, expected):
        assert _status(change, self.HIGHER) == expected

    @pytest.mark.parametrize(
        "change,expected", [(-50, "ok"), (24, "ok"), (25, "warn"), (80, "alert")]
    )
    def test_lower_is_better(self, change, expected):
        assert _status(change, self.LOWER) == expected

    def test_missing_change_is_ok(self):
        assert _status(None, self.HIGHER) == "ok"
        assert _status(float("nan"), self.HIGHER) == "ok"


def _daily(days=56, spike_day=None, spike=5.0):
    """Two regions, flat weekly pattern, optional spike in the last week."""
    dates = pd.date_range("2026-01-01", periods=days, freq="D")
    rows = []
    for i, d in enumerate(dates):
        for region in ("North", "South"):
            base = 1000 + (200 if d.day_of_week < 5 else -300)
            # Deterministic week-to-week wobble (+/-20) so the baseline has a
            # stable, non-zero spread. Random noise over 7 samples per weekday
            # gives flaky z-scores.
            value = base + (20 if (i // 7) % 2 else -20)
            if region == "North" and spike_day is not None and i == spike_day:
                value *= spike
            rows.append({"date": d, "region": region, "revenue": value, "orders": 10})
    return pd.DataFrame(rows)


CFG = {
    "report": {"period_days": 7},
    "dimensions": ["region"],
    "kpis": [
        {"name": "rev", "label": "Revenue", "formula": "sum(revenue)",
         "warn_change_pct": -5, "alert_change_pct": -15},
        {"name": "aov", "formula": "sum(revenue) / sum(orders)"},
    ],
    "anomaly_detection": {"enabled": True, "metric": "revenue", "z_threshold": 3},
}


class TestAnalyze:
    def test_periods_and_kpis(self):
        result = analyze(_daily(), CFG)
        assert "2026-02-19 to 2026-02-25" in result.period_label
        assert [k.name for k in result.kpis] == ["rev", "aov"]
        assert result.kpis[0].status == "ok"
        assert result.kpis[1].label == "aov"  # falls back to name

    def test_breakdown_by_dimension(self):
        result = analyze(_daily(), CFG)
        assert set(result.breakdowns["region"]) == {"North", "South"}

    def test_flags_injected_spike_in_right_region(self):
        result = analyze(_daily(spike_day=53), CFG)
        assert result.anomalies, "spike should be detected"
        top = result.anomalies[0]
        assert (top.dimension, top.value, top.date) == ("region", "North", "2026-02-23")
        assert top.z_score > 0

    def test_no_false_alarm_on_weekend_dip(self):
        # Weekends are 500 lower than weekdays; weekday-matched baselines
        # should not flag that as anomalous.
        result = analyze(_daily(), CFG)
        assert result.anomalies == []

    def test_anomaly_detection_can_be_disabled(self):
        cfg = {**CFG, "anomaly_detection": {"enabled": False}}
        assert analyze(_daily(spike_day=53), cfg).anomalies == []
