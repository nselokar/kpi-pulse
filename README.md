# KPI Pulse 📊

**Config-driven KPI reporting agent — same codebase, any domain.**

Point it at a CSV or SQL source, define your KPIs in a YAML file, and get an
executive-ready report with period-over-period analysis, threshold-based
status flags, seasonality-aware anomaly detection, and narrative commentary.
No code changes needed to onboard a new dataset, team, or client — only a
new config file.

```
┌─────────────┐    ┌──────────────┐    ┌──────────────────┐    ┌─────────────┐
│  Data Source │ →  │  KPI Engine   │ →  │ Anomaly Detection │ →  │   Report    │
│  (CSV / SQL) │    │ (YAML-defined │    │ (weekday-matched  │    │ (Markdown + │
│              │    │   formulas)   │    │    z-scores)      │    │ commentary) │
└─────────────┘    └──────────────┘    └──────────────────┘    └─────────────┘
        ▲                  ▲                     ▲
        └──────────────────┴─────────────────────┘
                    config/*.yaml  ← the only thing that changes per use case
```

## Why config-driven?

Most reporting automation is rebuilt from scratch for every dataset. KPI Pulse
inverts that: the engine is generic, and everything domain-specific — sources,
KPI formulas, thresholds, dimensions, output — lives in a config file. The
same repo ships two configs against the same dataset to prove it:

| Config | Lens | Window | KPIs |
|---|---|---|---|
| `config/sales_demo.yaml` | Sales performance | Weekly | Revenue, AOV, refund rate... |
| `config/ops_demo.yaml` | Operations health | Bi-weekly | Order volume, acquisition efficiency... |

## Quick start

```bash
git clone https://github.com/nselokar/kpi-pulse.git
cd kpi-pulse
pip install -r requirements.txt

# 1. Generate synthetic demo data (with injected anomalies to detect)
python data/generate_synthetic_data.py --days 120 --out data/sales_demo.csv

# 2. Run the report
python src/main.py --config config/sales_demo.yaml
```

Output lands in `output/kpi_report_<timestamp>.md`. See
[`examples/sample_report.md`](examples/sample_report.md) for what it produces —
note how it catches the injected regional outage, refund spike, and promo surge.

## Defining your own KPIs

KPIs are formulas over aggregates, defined entirely in YAML:

```yaml
kpis:
  - name: avg_order_value
    label: "Avg Order Value"
    formula: "sum(revenue) / sum(orders)"   # sum, mean, min, max, count + arithmetic
    format: "${:,.2f}"
    direction: higher_is_better             # or lower_is_better
    warn_change_pct: -8                     # 🟡 if it drops >8% vs prior period
    alert_change_pct: -20                   # 🔴 if it drops >20%
```

Formulas are parsed and validated (no arbitrary code execution) and evaluated
over both the current and prior period, so every KPI gets change %, a status
flag, and a spot in the commentary.

## Features

- **CSV and SQL sources** — SQL via SQLAlchemy connection string (MariaDB,
  Postgres, etc.); switching sources is a config edit
- **Period-over-period comparison** — configurable window (weekly, bi-weekly, monthly)
- **Threshold-based status flags** — warn/alert levels per KPI, direction-aware
- **Seasonality-aware anomaly detection** — weekday-matched z-scores per
  dimension value, so a quiet Sunday isn't a false alarm
- **Dimension breakdowns** — attribute movement to regions, channels, teams, etc.
- **Dual commentary modes** — deterministic rule-based narrative out of the box;
  set `ANTHROPIC_API_KEY` and it upgrades to LLM-written executive commentary
  with graceful fallback (default model `claude-sonnet-5-5`; override with
  `ANTHROPIC_MODEL`)
- **100% synthetic demo data** — the generator injects realistic anomalies
  (outage, refund spike, promo surge) so the detection has something to find

## Project structure

```
kpi-pulse/
├── config/
│   ├── sales_demo.yaml      # weekly sales lens
│   └── ops_demo.yaml        # bi-weekly ops lens (same data, different KPIs)
├── data/
│   └── generate_synthetic_data.py
├── src/
│   ├── main.py              # CLI entry point
│   ├── loader.py            # CSV/SQL loading
│   ├── kpi_engine.py        # formula evaluation, comparison, anomaly detection
│   └── report_builder.py    # Markdown rendering + commentary (rules or LLM)
├── tests/                   # pytest suite, offline, no API key needed
└── examples/
    └── sample_report.md     # what the output looks like
```

## Running tests

```bash
python -m pytest tests -q
```

Covers formula evaluation (including rejection of injected code), threshold
status logic, period comparison, weekday-matched anomaly detection, and the
LLM-to-rules commentary fallback.

## Roadmap

- [ ] HTML / PDF output formats
- [ ] Scheduled runs with email/Slack delivery
- [ ] Multi-source joins in config
- [ ] Trend charts embedded in reports
- [ ] Config validation with helpful error messages (JSON Schema)

## License

MIT
