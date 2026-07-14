"""
Synthetic data generator for KPI Pulse demos.

Generates a realistic daily sales dataset with seasonality, noise,
and a few injected anomalies so the KPI engine has something
interesting to flag. Fully synthetic — no real business data.

Usage:
    python data/generate_synthetic_data.py --days 120 --out data/sales_demo.csv
"""

import argparse
from datetime import date, timedelta

import numpy as np
import pandas as pd

REGIONS = ["North", "South", "East", "West"]
CHANNELS = ["Online", "Retail", "Partner"]


def generate(days: int, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = date.today() - timedelta(days=days)
    rows = []

    for d in range(days):
        current = start + timedelta(days=d)
        weekday = current.weekday()
        # Weekly seasonality: weekends dip for B2B-ish demo data
        season = 1.0 - 0.35 * (weekday >= 5)
        # Gentle upward trend
        trend = 1.0 + 0.002 * d

        for region in REGIONS:
            region_base = {"North": 12000, "South": 9500, "East": 11000, "West": 8000}[region]
            for channel in CHANNELS:
                channel_mult = {"Online": 1.4, "Retail": 1.0, "Partner": 0.6}[channel]
                revenue = region_base * channel_mult * season * trend
                revenue *= rng.normal(1.0, 0.08)  # noise

                orders = max(1, int(revenue / rng.normal(180, 15)))
                new_customers = max(0, int(orders * rng.normal(0.22, 0.05)))
                refunds = max(0.0, revenue * rng.normal(0.02, 0.01))

                rows.append(
                    {
                        "date": current.isoformat(),
                        "region": region,
                        "channel": channel,
                        "revenue": round(revenue, 2),
                        "orders": orders,
                        "new_customers": new_customers,
                        "refunds": round(refunds, 2),
                    }
                )

    df = pd.DataFrame(rows)

    # Inject anomalies so the report has something to talk about
    df = _inject_anomalies(df, rng)
    return df


def _inject_anomalies(df: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    dates = sorted(df["date"].unique())
    if len(dates) < 14:
        return df

    # 1. Revenue crash in one region for 3 days (e.g. outage)
    crash_days = dates[-7:-4]
    mask = (df["date"].isin(crash_days)) & (df["region"] == "West")
    df.loc[mask, "revenue"] *= 0.35
    df.loc[mask, "orders"] = (df.loc[mask, "orders"] * 0.35).astype(int)

    # 2. Refund spike in Online channel for 2 days (e.g. faulty batch)
    spike_days = dates[-4:-2]
    mask = (df["date"].isin(spike_days)) & (df["channel"] == "Online")
    df.loc[mask, "refunds"] *= 6.0

    # 3. One-day promo surge everywhere
    promo_day = dates[-3]
    mask = df["date"] == promo_day
    df.loc[mask, "revenue"] *= 1.5
    df.loc[mask, "orders"] = (df.loc[mask, "orders"] * 1.6).astype(int)
    df.loc[mask, "new_customers"] = (df.loc[mask, "new_customers"] * 2.0).astype(int)

    return df


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic sales data")
    parser.add_argument("--days", type=int, default=120, help="Number of days of data")
    parser.add_argument("--out", type=str, default="data/sales_demo.csv", help="Output CSV path")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    args = parser.parse_args()

    df = generate(args.days, args.seed)
    df.to_csv(args.out, index=False)
    print(f"Wrote {len(df):,} rows to {args.out}")


if __name__ == "__main__":
    main()
