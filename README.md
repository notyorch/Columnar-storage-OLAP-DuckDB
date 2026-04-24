# Columnar Storage OLAP vs PostgreSQL Benchmark Report

This repository contains the full workflow for the assignment: theory, data cleaning, PostgreSQL loading, DuckDB-on-Parquet queries, and benchmarking.

## 1) Objective and Context

Traditional OLTP engines such as PostgreSQL are optimized for transactions, consistency, and row-level writes. Analytical workloads, in contrast, are usually scan-heavy and aggregate-heavy, where columnar storage and vectorized execution can significantly reduce I/O and CPU overhead.

This project compares:

- PostgreSQL (row store, OLTP-oriented)
- DuckDB (in-process OLAP engine reading Parquet directly)

## 2) Row Store vs Column Store

### Physical model

- Row-oriented layout stores complete tuples together on each page.
- Columnar layout stores values by column, allowing selective scans and stronger compression.

### Why this matters for analytics

- Aggregations typically touch a subset of columns over many rows.
- Columnar files avoid reading unrelated attributes.
- Encodings and compression are more effective on homogeneous column segments.

## 3) Apache Parquet Internals

Parquet hierarchy:

1. File footer metadata
2. Row groups
3. Column chunks
4. Pages

Important optimization metadata:

- Schema and logical types
- Min/max statistics and null counts per row group
- Encoding/compression information

These support projection pushdown and row-group pruning (predicate pushdown).

### Conceptual diagram

```text
Parquet File
  |- Row Group 1
  |   |- Column Chunk: listing_id
  |   |- Column Chunk: country
  |   |- Column Chunk: revenue
  |   \- ...
  |- Row Group 2
  |   |- Column Chunk: listing_id
  |   |- Column Chunk: country
  |   \- ...
  \- Footer Metadata
      |- schema
      |- row-group statistics
      \- encodings/compression
```

## 4) DuckDB Architecture Summary

### In-process design

DuckDB runs inside the client process (Python/CLI), avoiding a separate DB server process for local analytics.

### Vectorized execution

Operators process batches (vectors) instead of single tuples, improving:

- CPU cache locality
- SIMD utilization
- per-row function-call overhead

## 5) Data Cleaning and Quality Findings

Cleaning is implemented in [scripts/clean_data.py](scripts/clean_data.py).

### Rules applied

- Standardize column names to snake_case
- Coerce numeric-like fields to numeric types
- Parse dates
- Normalize superhost booleans
- Filter invalid primary keys and invalid ranges
- Deduplicate by business keys

### Row-level anomaly findings (real run)

Source: [data_clean/cleaning_diagnostics.csv](data_clean/cleaning_diagnostics.csv)

| Dataset | Rows Before | Rows After | Invalid listing_id rows | Invalid date rows | Occupancy out of range | Negative revenue | Duplicates dropped |
|---|---:|---:|---:|---:|---:|---:|---:|
| listings | 38933 | 38597 | 336 | - | - | - | 0 |
| past_rates | 452395 | 452395 | 0 | 0 | 0 | 0 | 0 |

Interpretation:

- The main anomaly is malformed rows in listings where listing_id contains text fragments (shifted/corrupt row data).
- No occupancy/revenue/date anomalies were detected in past_rates after coercion.

## 6) PostgreSQL Schema and Load

- DDL is in [sql/postgres_schema.sql](sql/postgres_schema.sql).
- Loader is in [scripts/load_to_postgres.py](scripts/load_to_postgres.py).

The loader now maps cleaned Parquet fields into the strict PostgreSQL schema before insert (for example, `guests -> accommodates`, `baths -> bathrooms`, `min_nights -> minimum_nights`), preventing column mismatch failures.

## 7) Benchmark Queries

Query set: [benchmark_queries.sql](benchmark_queries.sql)

Patterns covered:

1. Narrow aggregation
2. Wide aggregation
3. Point lookup
4. Date-range filter + aggregation
5. Join + aggregation

## 8) Benchmark Results (Measured)

Execution source: [benchmark_results.csv](benchmark_results.csv), [benchmark_results_summary.csv](benchmark_results_summary.csv)

Current environment result:

- DuckDB timings were measured successfully.
- PostgreSQL timing could not be measured in this environment due to a local connection/auth decoding failure in client connection parameters.

| Query | DuckDB Avg (ms) | PostgreSQL Avg (ms) |
|---|---:|---:|
| Narrow aggregation | 11.577 | N/A |
| Wide aggregation | 69.101 | N/A |
| Point lookup | 25.511 | N/A |
| Date-range filter + aggregation | 8.226 | N/A |
| Join + aggregation | 46.723 | N/A |

## 9) Reflection

- PostgreSQL remains the strongest choice for transactional applications, high-concurrency writes, integrity constraints, and operational workloads.
- DuckDB plus Parquet is highly effective for local OLAP-style exploration with low setup overhead.
- A practical architecture combines both: OLTP source systems feeding Parquet/warehouse layers for analytics.

## 10) Reproducibility

Install dependencies:

```bash
pip install -r requirements.txt
```

Run cleaning:

```bash
python scripts/clean_data.py --input-dir . --output-dir data_clean
```

Run PostgreSQL load (if credentials are available):

```bash
set POSTGRES_URL=postgresql+psycopg2://USER:PASSWORD@HOST:5432/DBNAME
python scripts/load_to_postgres.py --input-dir data_clean --schema-sql sql/postgres_schema.sql
```

Set PostgreSQL environment variables for benchmarking (Windows PowerShell):

```powershell
$env:PGHOST = "HOST"
$env:PGPORT = "5432"
$env:PGDATABASE = "DBNAME"
$env:PGUSER = "USER"
$env:PGPASSWORD = "PASSWORD"
```

Run benchmark:

```bash
python scripts/benchmark.py --queries benchmark_queries.sql --clean-dir data_clean --repeats 3 --postgres-explain-analyze --output benchmark_results.csv
```

Notebook report: [report_notebook.ipynb](report_notebook.ipynb)
