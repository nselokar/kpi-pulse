"""
KPI engine — evaluates config-defined KPI formulas over the current
vs. prior period, assigns status, and runs z-score anomaly detection
per dimension value.

Formulas support: sum(col), mean(col), min(col), max(col), count(col),
combined with + - * / and parentheses.
    e.g.  "sum(revenue) / sum(orders)"
"""

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

_AGG_PATTERN = re.compile(r"(sum|mean|min|max|count)\((\w+)\)")
_SAFE_EXPR = re.compile(r"^[\d\s+\-*/().]+$")


@dataclass
class KPIResult:
    name: str
    label: str
    current: float
    prior: float
    change_pct: float | None
    status: str  # ok | warn | alert
    formatted_current: str
    formatted_prior: str
    direction: str


@dataclass
class Anomaly:
    date: str
    dimension: str
    value: str
    metric: str
    observed: float
    expected: float
    z_score: float


@dataclass
class AnalysisResult:
    period_label: str
    kpis: list[KPIResult] = field(default_factory=list)
    anomalies: list[Anomaly] = field(default_factory=list)
    breakdowns: dict = field(default_factory=dict)


def _evaluate_formula(formula: str, df: pd.DataFrame) -> float:
    """Safely evaluate a KPI formula by substituting aggregates, then
    validating that only numbers/operators remain before eval."""

    def repl(match: re.Match) -> str:
        agg, col = match.group(1), match.group(2)
        if col not in df.columns:
            raise ValueError(f"Column '{col}' in formula not found in data")
        series = df[col]
        value = {
            "sum": series.sum,
            "mean": series.mean,
            "min": series.min,
            "max": series.max,
            "count": series.count,
        }[agg]()
        return repr(float(value))

    expr = _AGG_PATTERN.sub(repl, formula)
    if not _SAFE_EXPR.match(expr):
        raise ValueError(f"Formula contains unsupported tokens: {formula}")
    try:
        return float(eval(expr, {"__builtins__": {}}, {}))  # noqa: S307 — expr validated above
    except ZeroDivisionError:
        return float("nan")


def _status(change_pct: float | None, kpi_cfg: dict) -> str:
    if change_pct is None or np.isnan(change_pct):
        return "ok"

    direction = kpi_cfg.get("direction", "higher_is_better")
    warn = kpi_cfg.get("warn_change_pct")
    alert = kpi_cfg.get("alert_change_pct")

    # For higher_is_better, thresholds are negative (drops are bad).
    # For lower_is_better, thresholds are positive (rises are bad).
    if direction == "higher_is_better":
        if alert is not None and change_pct <= alert:
            return "alert"
        if warn is not None and change_pct <= warn:
            return "warn"
    else:
        if alert is not None and change_pct >= alert:
            return "alert"
        if warn is not None and change_pct >= warn:
            return "warn"
    return "ok"


def analyze(df: pd.DataFrame, cfg: dict) -> AnalysisResult:
    period_days = int(cfg["report"].get("period_days", 7))
    end = df["date"].max()
    current_start = end - pd.Timedelta(days=period_days - 1)
    prior_start = current_start - pd.Timedelta(days=period_days)
    prior_end = current_start - pd.Timedelta(days=1)

    current_df = df[df["date"] >= current_start]
    prior_df = df[(df["date"] >= prior_start) & (df["date"] <= prior_end)]

    result = AnalysisResult(
        period_label=(
            f"{current_start.date()} to {end.date()} "
            f"(vs. {prior_start.date()} to {prior_end.date()})"
        )
    )

    # --- KPI evaluation ------------------------------------------------
    for kpi_cfg in cfg.get("kpis", []):
        current = _evaluate_formula(kpi_cfg["formula"], current_df)
        prior = _evaluate_formula(kpi_cfg["formula"], prior_df)

        change_pct = None
        if prior and not np.isnan(prior) and prior != 0:
            change_pct = (current - prior) / abs(prior) * 100

        fmt = kpi_cfg.get("format", "{:,.2f}")
        result.kpis.append(
            KPIResult(
                name=kpi_cfg["name"],
                label=kpi_cfg.get("label", kpi_cfg["name"]),
                current=current,
                prior=prior,
                change_pct=change_pct,
                status=_status(change_pct, kpi_cfg),
                formatted_current=fmt.format(current) if not np.isnan(current) else "n/a",
                formatted_prior=fmt.format(prior) if not np.isnan(prior) else "n/a",
                direction=kpi_cfg.get("direction", "higher_is_better"),
            )
        )

    # --- Dimension breakdowns (current period) -------------------------
    for dim in cfg.get("dimensions", []):
        if dim in current_df.columns:
            first_metric_col = _first_numeric_metric(cfg)
            if first_metric_col and first_metric_col in current_df.columns:
                result.breakdowns[dim] = (
                    current_df.groupby(dim)[first_metric_col]
                    .sum()
                    .sort_values(ascending=False)
                    .to_dict()
                )

    # --- Anomaly detection ---------------------------------------------
    ad_cfg = cfg.get("anomaly_detection", {})
    if ad_cfg.get("enabled", False):
        result.anomalies = _detect_anomalies(
            df,
            metric=ad_cfg.get("metric", "revenue"),
            dims=cfg.get("dimensions", []),
            z_threshold=float(ad_cfg.get("z_threshold", 2.5)),
            window_start=current_start,
        )

    return result


def _first_numeric_metric(cfg: dict) -> str | None:
    """Pull the first raw column referenced in KPI formulas, for breakdowns."""
    for kpi_cfg in cfg.get("kpis", []):
        match = _AGG_PATTERN.search(kpi_cfg["formula"])
        if match:
            return match.group(2)
    return None


def _detect_anomalies(
    df: pd.DataFrame,
    metric: str,
    dims: list[str],
    z_threshold: float,
    window_start: pd.Timestamp,
) -> list[Anomaly]:
    """Z-score anomaly detection on the daily series for each dimension value,
    reported only for the current analysis window."""
    anomalies: list[Anomaly] = []
    if metric not in df.columns:
        return anomalies

    for dim in dims:
        if dim not in df.columns:
            continue
        for value, group in df.groupby(dim):
            daily = group.groupby("date")[metric].sum()
            if len(daily) < 28:
                continue
            baseline = daily[daily.index < window_start]
            recent = daily[daily.index >= window_start]
            for day, observed in recent.items():
                # Weekday-matched baseline handles weekly seasonality
                same_weekday = baseline[baseline.index.day_of_week == day.day_of_week]
                if len(same_weekday) < 4:
                    continue
                mean, std = same_weekday.mean(), same_weekday.std()
                if not std or np.isnan(std):
                    continue
                z = (observed - mean) / std
                if abs(z) >= z_threshold:
                    anomalies.append(
                        Anomaly(
                            date=str(day.date()),
                            dimension=dim,
                            value=str(value),
                            metric=metric,
                            observed=round(float(observed), 2),
                            expected=round(float(mean), 2),
                            z_score=round(float(z), 2),
                        )
                    )

    anomalies.sort(key=lambda a: abs(a.z_score), reverse=True)
    return anomalies
