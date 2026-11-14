"""
Report builder — renders the analysis into a Markdown report with
executive commentary.

Commentary modes:
  rules — deterministic, template-based narrative (no dependencies)
  llm   — Claude-generated narrative (requires ANTHROPIC_API_KEY)
  auto  — llm if API key present, otherwise rules
"""

import json
import os
from datetime import datetime

from kpi_engine import AnalysisResult

STATUS_ICON = {"ok": "🟢", "warn": "🟡", "alert": "🔴"}

# Override with ANTHROPIC_MODEL=<model id> to try another model.
DEFAULT_MODEL = "claude-sonnet-5-5"


# ---------------------------------------------------------------------------
# Commentary
# ---------------------------------------------------------------------------

def _rule_based_commentary(result: AnalysisResult) -> str:
    lines = []

    alerts = [k for k in result.kpis if k.status == "alert"]
    warns = [k for k in result.kpis if k.status == "warn"]
    improving = [
        k
        for k in result.kpis
        if k.change_pct is not None
        and (
            (k.direction == "higher_is_better" and k.change_pct > 2)
            or (k.direction == "lower_is_better" and k.change_pct < -2)
        )
    ]

    if not alerts and not warns:
        lines.append(
            "Overall performance is stable this period, with all KPIs within "
            "expected thresholds."
        )
    if alerts:
        names = ", ".join(f"**{k.label}** ({k.change_pct:+.1f}%)" for k in alerts)
        lines.append(
            f"⚠️ Immediate attention needed: {names} breached alert thresholds "
            "versus the prior period."
        )
    if warns:
        names = ", ".join(f"**{k.label}** ({k.change_pct:+.1f}%)" for k in warns)
        lines.append(f"Watchlist: {names} moved past warning thresholds.")
    if improving:
        names = ", ".join(f"**{k.label}** ({k.change_pct:+.1f}%)" for k in improving)
        lines.append(f"Positive momentum: {names}.")

    if result.anomalies:
        top = result.anomalies[0]
        direction = "above" if top.z_score > 0 else "below"
        lines.append(
            f"Anomaly detection flagged {len(result.anomalies)} daily outlier(s); "
            f"the largest was {top.dimension} = {top.value} on {top.date}, "
            f"{direction} baseline with z-score {top.z_score}."
        )
        lines.append(
            "Recommended next step: investigate the flagged dimension values for "
            "operational causes (outages, promos, data issues) before the next cycle."
        )

    return "\n\n".join(lines)


def _llm_commentary(result: AnalysisResult) -> str:
    """Generate narrative commentary via the Anthropic API."""
    import anthropic  # lazy import — optional dependency

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
    payload = {
        "period": result.period_label,
        "kpis": [
            {
                "label": k.label,
                "current": k.formatted_current,
                "prior": k.formatted_prior,
                "change_pct": round(k.change_pct, 1) if k.change_pct is not None else None,
                "status": k.status,
            }
            for k in result.kpis
        ],
        "anomalies": [vars(a) for a in result.anomalies[:5]],
        "breakdowns": result.breakdowns,
    }

    message = client.messages.create(
        model=os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL),
        # Thinking is on by default and counts toward max_tokens; low effort
        # keeps it short for a summary task while leaving room for the text.
        max_tokens=4000,
        extra_body={"output_config": {"effort": "low"}},
        messages=[
            {
                "role": "user",
                "content": (
                    "You are a senior performance analyst. Write a concise executive "
                    "commentary (3-5 short paragraphs, Markdown) for this KPI report. "
                    "Focus on what changed, why it likely changed given the anomalies, "
                    "and one or two recommended actions. Do not repeat the full table.\n\n"
                    f"{json.dumps(payload, indent=2)}"
                ),
            }
        ],
    )
    if message.stop_reason == "refusal":
        raise RuntimeError("model declined the commentary request")
    text = "".join(block.text for block in message.content if block.type == "text")
    if not text.strip():
        raise RuntimeError(f"empty commentary (stop_reason={message.stop_reason})")
    return text


def build_commentary(result: AnalysisResult, mode: str = "auto") -> str:
    if mode == "rules":
        return _rule_based_commentary(result)
    if mode == "llm":
        return _llm_commentary(result)
    # auto
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return _llm_commentary(result)
        except Exception as exc:  # fall back gracefully
            print(f"LLM commentary failed ({exc}); falling back to rule-based.")
    return _rule_based_commentary(result)


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------

def render_markdown(result: AnalysisResult, cfg: dict) -> str:
    title = cfg["report"].get("title", "KPI Report")
    commentary = build_commentary(result, cfg.get("commentary", {}).get("mode", "auto"))

    md = [
        f"# {title}",
        "",
        f"**Period:** {result.period_label}  ",
        f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "## Executive Commentary",
        "",
        commentary,
        "",
        "## KPI Summary",
        "",
        "| KPI | Current | Prior | Change | Status |",
        "|---|---|---|---|---|",
    ]

    for k in result.kpis:
        change = f"{k.change_pct:+.1f}%" if k.change_pct is not None else "n/a"
        md.append(
            f"| {k.label} | {k.formatted_current} | {k.formatted_prior} "
            f"| {change} | {STATUS_ICON[k.status]} {k.status.upper()} |"
        )

    if result.breakdowns:
        md += ["", "## Breakdowns (Current Period)"]
        for dim, values in result.breakdowns.items():
            md += ["", f"### By {dim.title()}", "", "| Value | Total |", "|---|---|"]
            for value, total in values.items():
                md.append(f"| {value} | {total:,.0f} |")

    if result.anomalies:
        md += [
            "",
            "## Anomalies Detected",
            "",
            "| Date | Dimension | Value | Observed | Baseline | Z-Score |",
            "|---|---|---|---|---|---|",
        ]
        for a in result.anomalies:
            md.append(
                f"| {a.date} | {a.dimension} | {a.value} "
                f"| {a.observed:,.0f} | {a.expected:,.0f} | {a.z_score:+.2f} |"
            )

    md += ["", "---", "*Generated by KPI Pulse — config-driven KPI reporting.*", ""]
    return "\n".join(md)
