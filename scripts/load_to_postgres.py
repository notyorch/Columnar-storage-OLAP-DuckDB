from __future__ import annotations

from pathlib import Path
import argparse
import os

import pandas as pd
from sqlalchemy import create_engine, text


def read_sql_statements(path: Path) -> list[str]:
    raw = path.read_text(encoding="utf-8")
    return [stmt.strip() for stmt in raw.split(";") if stmt.strip()]


def normalize_listings_for_postgres(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    # Align source columns with the strict SQL schema expected by PostgreSQL.
    if "accommodates" not in df.columns and "guests" in df.columns:
        df["accommodates"] = df["guests"]
    if "bathrooms" not in df.columns and "baths" in df.columns:
        df["bathrooms"] = df["baths"]
    if "minimum_nights" not in df.columns and "min_nights" in df.columns:
        df["minimum_nights"] = df["min_nights"]

    expected = [
        "listing_id",
        "country",
        "city",
        "room_type",
        "superhost",
        "accommodates",
        "bedrooms",
        "bathrooms",
        "beds",
        "minimum_nights",
        "maximum_nights",
        "price",
    ]

    for col in expected:
        if col not in df.columns:
            df[col] = pd.NA

    numeric_cols = [
        "listing_id",
        "accommodates",
        "bedrooms",
        "bathrooms",
        "beds",
        "minimum_nights",
        "maximum_nights",
        "price",
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    if "listing_id" in df.columns:
        df = df[df["listing_id"].notna()].copy()
        df["listing_id"] = df["listing_id"].astype("int64")

    return df[expected]


def normalize_past_rates_for_postgres(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    expected = [
        "listing_id",
        "date",
        "country",
        "city",
        "occupancy",
        "rate_avg",
        "booked_rate_avg",
        "revenue",
        "length_of_stay_avg",
        "booking_lead_time_avg",
    ]

    for col in expected:
        if col not in df.columns:
            df[col] = pd.NA

    for col in [
        "listing_id",
        "occupancy",
        "rate_avg",
        "booked_rate_avg",
        "revenue",
        "length_of_stay_avg",
        "booking_lead_time_avg",
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    df = df[df["listing_id"].notna() & df["date"].notna()].copy()
    df["listing_id"] = df["listing_id"].astype("int64")

    return df[expected]


def main() -> None:
    parser = argparse.ArgumentParser(description="Load cleaned parquet files into PostgreSQL.")
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("data_clean"),
        help="Directory with listings_clean.parquet and past_rates_clean.parquet",
    )
    parser.add_argument(
        "--schema-sql",
        type=Path,
        default=Path("sql/postgres_schema.sql"),
        help="Path to SQL schema file",
    )
    args = parser.parse_args()

    postgres_url = os.getenv("POSTGRES_URL")
    if not postgres_url:
        raise EnvironmentError(
            "POSTGRES_URL is not set. Example: postgresql+psycopg2://user:pass@localhost:5432/airbnb"
        )

    listings_path = args.input_dir / "listings_clean.parquet"
    rates_path = args.input_dir / "past_rates_clean.parquet"

    if not listings_path.exists() or not rates_path.exists():
        missing = [str(p) for p in [listings_path, rates_path] if not p.exists()]
        raise FileNotFoundError(f"Missing cleaned parquet file(s): {missing}")

    listings = normalize_listings_for_postgres(pd.read_parquet(listings_path))
    rates = normalize_past_rates_for_postgres(pd.read_parquet(rates_path))

    engine = create_engine(postgres_url)
    with engine.begin() as conn:
        for stmt in read_sql_statements(args.schema_sql):
            conn.execute(text(stmt))

    listings.to_sql("listings", engine, if_exists="append", index=False, method="multi", chunksize=5000)
    rates.to_sql("past_rates", engine, if_exists="append", index=False, method="multi", chunksize=5000)

    print("PostgreSQL load complete")
    print(f"Loaded listings rows: {len(listings)}")
    print(f"Loaded past_rates rows: {len(rates)}")


if __name__ == "__main__":
    main()
