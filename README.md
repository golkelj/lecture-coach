# tabular-convert

A local Python CLI for converting CSV datasets to compressed Parquet files.
It preserves source files and refuses to overwrite existing outputs.

## Usage

```bash
uv sync
uv run tabular-convert convert examples/sales.csv
```
