from __future__ import annotations

from pathlib import Path
import argparse

import duckdb
import pandas as pd


NUMERIC_CANDIDATES = {
    "listing_id",
    "occupancy",
    "rate_avg",
    "booked_rate_avg",
    "revenue",
    "length_of_stay_avg",
    "booking_lead_time_avg",
    "accommodates",
    "bedrooms",
    "bathrooms",
    "beds",
    "minimum_nights",
    "maximum_nights",
    "price",
    "photos_count",
    "latitude",
    "longitude",
    "guests",
    "baths",
    "cleaning_fee",
    "extra_guest_fee",
    "num_reviews",
    "rating_overall",
    "rating_accuracy",
    "rating_checkin",
    "rating_cleanliness",
    "rating_communication",
    "rating_location",
    "rating_value",
    "ttm_revenue",
    "ttm_revenue_native",
    "ttm_avg_rate",
    "ttm_avg_rate_native",
    "ttm_occupancy",
    "ttm_adjusted_occupancy",
    "ttm_revpar",
    "ttm_revpar_native",
    "ttm_adjusted_revpar",
    "ttm_adjusted_revpar_native",
    "ttm_reserved_days",
    "ttm_blocked_days",
    "ttm_available_days",
    "ttm_total_days",
    "l90d_revenue",
    "l90d_revenue_native",
    "l90d_avg_rate",
    "l90d_avg_rate_native",
    "l90d_occupancy",
    "l90d_adjusted_occupancy",
    "l90d_revpar",
    "l90d_revpar_native",
    "l90d_adjusted_revpar",
    "l90d_adjusted_revpar_native",
    "l90d_reserved_days",
    "l90d_blocked_days",
    "l90d_available_days",
    "l90d_total_days",
}


def snake_case_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [
        c.strip().lower().replace(" ", "_").replace("-", "_") for c in df.columns
    ]
    return df


def coerce_known_types(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = df.replace(r"^\s*$", pd.NA, regex=True)

    for col in df.columns:
        if col in NUMERIC_CANDIDATES:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date

    if "superhost" in df.columns:
        as_text = df["superhost"].astype(str).str.strip().str.lower()
        mapping = {
            "t": True,
            "true": True,
            "1": True,
            "yes": True,
            "y": True,
            "f": False,
            "false": False,
            "0": False,
            "no": False,
            "n": False,
        }
        df["superhost"] = as_text.map(mapping)

    return df


def basic_quality_filters(df: pd.DataFrame, is_rates: bool) -> tuple[pd.DataFrame, dict[str, int]]:
    df = df.copy()
    diagnostics: dict[str, int] = {}

    before_rows = len(df)

    if "listing_id" in df.columns:
        invalid_listing_id = df["listing_id"].isna().sum()
        diagnostics["invalid_listing_id_rows"] = int(invalid_listing_id)
        df = df[df["listing_id"].notna()]
        df["listing_id"] = df["listing_id"].astype("int64")

    if is_rates and "date" in df.columns:
        invalid_date = df["date"].isna().sum()
        diagnostics["invalid_date_rows"] = int(invalid_date)
        df = df[df["date"].notna()]

    if "occupancy" in df.columns:
        out_of_range_occupancy = ((df["occupancy"].notna()) & ((df["occupancy"] < 0) | (df["occupancy"] > 1))).sum()
        diagnostics["out_of_range_occupancy_rows"] = int(out_of_range_occupancy)
        df = df[(df["occupancy"].isna()) | ((df["occupancy"] >= 0) & (df["occupancy"] <= 1))]

    for col in ["ttm_occupancy", "ttm_adjusted_occupancy", "l90d_occupancy", "l90d_adjusted_occupancy"]:
        if col in df.columns:
            df = df[(df[col].isna()) | ((df[col] >= 0) & (df[col] <= 1))]

    if "revenue" in df.columns:
        negative_revenue = ((df["revenue"].notna()) & (df["revenue"] < 0)).sum()
        diagnostics["negative_revenue_rows"] = int(negative_revenue)
        df = df[(df["revenue"].isna()) | (df["revenue"] >= 0)]

    diagnostics["rows_dropped_by_filters"] = int(before_rows - len(df))

    return df, diagnostics


def deduplicate(df: pd.DataFrame, is_rates: bool) -> tuple[pd.DataFrame, int]:
    before_rows = len(df)
    if is_rates and {"listing_id", "date"}.issubset(df.columns):
        deduped = df.drop_duplicates(subset=["listing_id", "date"], keep="last")
    elif not is_rates and "listing_id" in df.columns:
        deduped = df.drop_duplicates(subset=["listing_id"], keep="last")
    else:
        deduped = df.drop_duplicates()
    return deduped, int(before_rows - len(deduped))


def clean_one_parquet(input_path: Path, is_rates: bool) -> tuple[pd.DataFrame, dict[str, int]]:
    con = duckdb.connect()
    try:
        df = con.execute("SELECT * FROM read_parquet(?)", [str(input_path)]).fetchdf()
    finally:
        con.close()

    df = snake_case_columns(df)
    df = coerce_known_types(df)
    rows_before = len(df)
    df, diagnostics = basic_quality_filters(df, is_rates=is_rates)
    df, duplicates_dropped = deduplicate(df, is_rates=is_rates)
    diagnostics["duplicates_dropped"] = duplicates_dropped
    diagnostics["rows_before"] = rows_before
    diagnostics["rows_after"] = len(df)
    return df, diagnostics


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean Airbnb parquet files with DuckDB + Pandas.")
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("."),
        help="Directory containing listings.parquet and past_rates.parquet",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data_clean"),
        help="Output directory for cleaned parquet files",
    )
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)

    listings_in = args.input_dir / "listings.parquet"
    rates_in = args.input_dir / "past_rates.parquet"

    if not listings_in.exists() or not rates_in.exists():
        missing = [str(p) for p in [listings_in, rates_in] if not p.exists()]
        raise FileNotFoundError(f"Missing required input parquet file(s): {missing}")

    listings, listings_diag = clean_one_parquet(listings_in, is_rates=False)
    rates, rates_diag = clean_one_parquet(rates_in, is_rates=True)

    listings_out = args.output_dir / "listings_clean.parquet"
    rates_out = args.output_dir / "past_rates_clean.parquet"

    listings.to_parquet(listings_out, index=False)
    rates.to_parquet(rates_out, index=False)

    report = pd.DataFrame(
        [
            {
                "dataset": "listings",
                "rows": len(listings),
                "columns": len(listings.columns),
                "path": str(listings_out),
            },
            {
                "dataset": "past_rates",
                "rows": len(rates),
                "columns": len(rates.columns),
                "path": str(rates_out),
            },
        ]
    )
    report_path = args.output_dir / "cleaning_summary.csv"
    report.to_csv(report_path, index=False)

    diagnostics = pd.DataFrame(
        [
            {"dataset": "listings", **listings_diag},
            {"dataset": "past_rates", **rates_diag},
        ]
    )
    diagnostics_path = args.output_dir / "cleaning_diagnostics.csv"
    diagnostics.to_csv(diagnostics_path, index=False)

    print("Cleaning complete")
    print(report.to_string(index=False))
    print(f"Summary written to: {report_path}")
    print(f"Diagnostics written to: {diagnostics_path}")


if __name__ == "__main__":
    main()
