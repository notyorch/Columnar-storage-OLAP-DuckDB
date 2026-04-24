from __future__ import annotations

from pathlib import Path
import argparse
import os
import re
import time

import duckdb
import pandas as pd
import psycopg2
from psycopg2 import OperationalError


QUERY_PATTERN = re.compile(
    r"--\s*(\d+)\.\s*([^\n]+)\n(.*?)(?=(?:\n--\s*\d+\.|\Z))",
    flags=re.DOTALL,
)


def load_queries(sql_path: Path) -> list[tuple[int, str, str]]:
    text = sql_path.read_text(encoding="utf-8")
    matches = QUERY_PATTERN.findall(text)
    queries: list[tuple[int, str, str]] = []
    for qid_str, title, body in matches:
        sql = body.strip()
        if sql.endswith(";"):
            sql = sql[:-1]
        queries.append((int(qid_str), title.strip(), sql.strip()))
    if not queries:
        raise ValueError("Could not parse queries from benchmark SQL file.")
    return sorted(queries, key=lambda x: x[0])


def benchmark_duckdb(
    queries: list[tuple[int, str, str]],
    listings_parquet: Path,
    rates_parquet: Path,
    repeats: int,
) -> pd.DataFrame:
    con = duckdb.connect()
    listings_path = str(listings_parquet).replace("\\", "/").replace("'", "''")
    rates_path = str(rates_parquet).replace("\\", "/").replace("'", "''")
    con.execute(f"CREATE OR REPLACE VIEW listings AS SELECT * FROM read_parquet('{listings_path}')")
    con.execute(f"CREATE OR REPLACE VIEW past_rates AS SELECT * FROM read_parquet('{rates_path}')")

    rows: list[dict[str, object]] = []
    for qid, title, sql in queries:
        runs_ms: list[float] = []
        for _ in range(repeats):
            start = time.perf_counter()
            con.execute(sql).fetchall()
            end = time.perf_counter()
            runs_ms.append((end - start) * 1000)

        rows.append(
            {
                "query_id": qid,
                "query": title,
                "engine": "duckdb",
                "avg_ms": sum(runs_ms) / len(runs_ms),
                "min_ms": min(runs_ms),
                "max_ms": max(runs_ms),
                "runs_ms": ", ".join(f"{v:.3f}" for v in runs_ms),
            }
        )

    con.close()
    return pd.DataFrame(rows)


def parse_execution_time_ms(explain_rows: list[tuple[str]]) -> float | None:
    for (line,) in explain_rows:
        m = re.search(r"Execution Time:\s*([0-9]+(?:\.[0-9]+)?)\s*ms", line)
        if m:
            return float(m.group(1))
    return None


def benchmark_postgres(
    queries: list[tuple[int, str, str]],
    repeats: int,
    use_explain_analyze: bool,
) -> pd.DataFrame:
    host = os.getenv("PGHOST", "localhost")
    port = int(os.getenv("PGPORT", "5432"))
    dbname = os.getenv("PGDATABASE", "postgres")
    user = os.getenv("PGUSER", "postgres")
    password = os.getenv("PGPASSWORD", "postgres")

    conn = psycopg2.connect(host=host, port=port, dbname=dbname, user=user, password=password)
    rows: list[dict[str, object]] = []

    try:
        with conn.cursor() as cur:
            for qid, title, sql in queries:
                runs_ms: list[float] = []
                for _ in range(repeats):
                    if use_explain_analyze:
                        cur.execute(f"EXPLAIN ANALYZE {sql}")
                        explain_rows = cur.fetchall()
                        execution_ms = parse_execution_time_ms(explain_rows)
                        if execution_ms is None:
                            raise RuntimeError(
                                f"Could not parse Execution Time from EXPLAIN ANALYZE output for query {qid}"
                            )
                        runs_ms.append(execution_ms)
                    else:
                        start = time.perf_counter()
                        cur.execute(sql)
                        cur.fetchall()
                        end = time.perf_counter()
                        runs_ms.append((end - start) * 1000)

                rows.append(
                    {
                        "query_id": qid,
                        "query": title,
                        "engine": "postgres",
                        "avg_ms": sum(runs_ms) / len(runs_ms),
                        "min_ms": min(runs_ms),
                        "max_ms": max(runs_ms),
                        "runs_ms": ", ".join(f"{v:.3f}" for v in runs_ms),
                    }
                )
    finally:
        conn.close()

    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark DuckDB parquet queries vs PostgreSQL tables.")
    parser.add_argument("--queries", type=Path, default=Path("benchmark_queries.sql"), help="Path to SQL file")
    parser.add_argument(
        "--clean-dir",
        type=Path,
        default=Path("data_clean"),
        help="Directory containing cleaned parquet files",
    )
    parser.add_argument("--repeats", type=int, default=3, help="Number of runs per query per engine")
    parser.add_argument(
        "--postgres-explain-analyze",
        action="store_true",
        help="Measure PostgreSQL using EXPLAIN ANALYZE execution time",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("benchmark_results.csv"),
        help="CSV output path",
    )
    args = parser.parse_args()

    listings_parquet = args.clean_dir / "listings_clean.parquet"
    rates_parquet = args.clean_dir / "past_rates_clean.parquet"

    if not listings_parquet.exists() or not rates_parquet.exists():
        missing = [str(p) for p in [listings_parquet, rates_parquet] if not p.exists()]
        raise FileNotFoundError(f"Missing cleaned parquet file(s): {missing}")

    queries = load_queries(args.queries)

    duckdb_df = benchmark_duckdb(queries, listings_parquet, rates_parquet, args.repeats)
    try:
        postgres_df = benchmark_postgres(queries, args.repeats, args.postgres_explain_analyze)
    except (OperationalError, Exception) as exc:
        print(f"Warning: PostgreSQL benchmark skipped due to connection error: {exc}")
        postgres_df = pd.DataFrame(
            columns=["query_id", "query", "engine", "avg_ms", "min_ms", "max_ms", "runs_ms"]
        )

    result = pd.concat([duckdb_df, postgres_df], ignore_index=True)
    summary = (
        result.pivot(index=["query_id", "query"], columns="engine", values="avg_ms")
        .reset_index()
        .sort_values("query_id")
    )

    if {"duckdb", "postgres"}.issubset(summary.columns):
        summary["winner"] = summary.apply(
            lambda r: "duckdb" if r["duckdb"] < r["postgres"] else "postgres", axis=1
        )
        summary["speedup_x"] = summary.apply(
            lambda r: (r["postgres"] / r["duckdb"]) if r["duckdb"] else None,
            axis=1,
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.output, index=False)

    summary_out = args.output.with_name(args.output.stem + "_summary.csv")
    summary.to_csv(summary_out, index=False)

    print("Benchmark complete")
    print("Detailed timing:")
    print(result.to_string(index=False))
    print("\nAverage comparison:")
    print(summary.to_string(index=False))
    print(f"\nSaved: {args.output}")
    print(f"Saved: {summary_out}")


if __name__ == "__main__":
    main()
