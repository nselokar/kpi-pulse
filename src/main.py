"""
KPI Pulse — config-driven KPI reporting agent.

Usage:
    python src/main.py --config config/sales_demo.yaml
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))

from kpi_engine import analyze  # noqa: E402
from loader import load_data  # noqa: E402
from report_builder import render_markdown  # noqa: E402


def main():
    # Windows consoles and pipes default to cp1252, which cannot print the
    # arrows and check marks below. Force UTF-8 (Python 3.7+).
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="KPI Pulse — config-driven KPI reports")
    parser.add_argument("--config", required=True, help="Path to YAML config")
    parser.add_argument("--out", default=None, help="Override output file path")
    args = parser.parse_args()

    with open(args.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    print(f"Loading data ({cfg['source'].get('type', 'csv')})...")
    df = load_data(cfg["source"])
    print(f"  {len(df):,} rows | {df['date'].min().date()} → {df['date'].max().date()}")

    print("Analyzing KPIs...")
    result = analyze(df, cfg)
    alerts = sum(1 for k in result.kpis if k.status == "alert")
    print(f"  {len(result.kpis)} KPIs | {alerts} alert(s) | {len(result.anomalies)} anomalies")

    print("Building report...")
    report = render_markdown(result, cfg)

    out_dir = Path(cfg["report"].get("output_dir", "output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = (
        Path(args.out)
        if args.out
        else out_dir / f"kpi_report_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
    )
    out_path.write_text(report, encoding="utf-8")
    print(f"✓ Report written to {out_path}")


if __name__ == "__main__":
    main()
