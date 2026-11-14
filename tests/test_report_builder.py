import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import report_builder  # noqa: E402
from kpi_engine import AnalysisResult, Anomaly, KPIResult  # noqa: E402


def _result():
    return AnalysisResult(
        period_label="2026-02-19 to 2026-02-25 (vs. 2026-02-12 to 2026-02-18)",
        kpis=[
            KPIResult("rev", "Revenue", 800.0, 1000.0, -20.0, "alert",
                      "$800", "$1,000", "higher_is_better"),
            KPIResult("orders", "Orders", 110.0, 100.0, 10.0, "ok",
                      "110", "100", "higher_is_better"),
        ],
        anomalies=[Anomaly("2026-02-23", "region", "North", "revenue", 50.0, 1000.0, -9.1)],
        breakdowns={"region": {"North": 300.0, "South": 500.0}},
    )


def test_rule_commentary_mentions_alert_and_anomaly():
    text = report_builder.build_commentary(_result(), mode="rules")
    assert "Revenue" in text
    assert "North" in text


def test_auto_without_key_uses_rules(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    called = []
    monkeypatch.setattr(report_builder, "_llm_commentary", lambda r: called.append(1))
    report_builder.build_commentary(_result(), mode="auto")
    assert not called


def test_auto_falls_back_to_rules_when_llm_fails(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")

    def boom(_):
        raise RuntimeError("model declined the commentary request")

    monkeypatch.setattr(report_builder, "_llm_commentary", boom)
    text = report_builder.build_commentary(_result(), mode="auto")
    assert text == report_builder._rule_based_commentary(_result())


def test_render_markdown_has_title_table_and_status(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cfg = {"report": {"title": "Test Pulse"}, "commentary": {"mode": "rules"}}
    md = report_builder.render_markdown(_result(), cfg)
    assert md.startswith("# Test Pulse")
    assert "Revenue" in md and "$800" in md
    assert report_builder.STATUS_ICON["alert"] in md
