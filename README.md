# tabular-convert

A local Python CLI that converts CSV datasets to compressed Parquet, previews batch
jobs, and validates converted results. It helps students and data scientists move
datasets without silently replacing existing outputs or losing track of conversion
failures. No API key, account, or network access is needed during use.

## Usage

```bash
# Install from GitHub inside a uv-managed Python project (after publication):
uv add "git+https://github.com/golkelj/lecture-coach.git"
uv run tabular-convert --help
```

Requires Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).
The repository retains its original `lecture-coach` name; the installed command
and package are named `tabular-convert`.

For a standalone command, use:

```bash
uv tool install "git+https://github.com/golkelj/lecture-coach.git"
tabular-convert --help
```

### Convert a file

```bash
uv run tabular-convert convert data.csv
```

Creates `data.parquet` beside the CSV using Zstandard compression. The source is
never edited. Existing outputs are skipped unless you pass `--overwrite`.

### Paths with spaces

Wrap file and folder paths in quotes when they contain spaces:

```bash
uv run tabular-convert convert "class data/sales report.csv" --output-dir "converted data"
uv run tabular-convert inspect "converted data/sales report.parquet"
```

### Preview or run a batch

```bash
uv run tabular-convert convert data/ --output-dir parquet/ --recursive --dry-run
uv run tabular-convert convert data/ --output-dir parquet/ --recursive
```

Recursion is opt-in. Relative subfolder paths are preserved, so
`data/january/sales.csv` becomes `parquet/january/sales.parquet`. CSV extensions
are matched case-insensitively. Symbolic-link files are skipped during folder
scans. Dry runs create no files or directories and do not parse CSV contents.

### Choose CSV and Parquet options

```bash
uv run tabular-convert convert data.csv --compression snappy
uv run tabular-convert convert data.csv --delimiter ';' --encoding latin1
uv run tabular-convert convert identifiers.csv --all-strings
```

Compression choices: `zstd` (default), `snappy`, `gzip`, and `none`.
The delimiter must be one ASCII character; `'\t'` is accepted for tabs.
Use `--all-strings` to preserve text such as `00123`, rather than infer it as a
number. Default inference uses PyArrow's CSV rules, including its default null
markers. With `--all-strings`, empty strings and text null markers remain text.

### Inspect and validate

```bash
uv run tabular-convert inspect parquet/data.parquet
uv run tabular-convert validate data.csv parquet/data.parquet
uv run tabular-convert validate data.csv parquet/data.parquet --values
```

Inspection lists row count, columns, types, and null counts. Validation checks
row count, column names/order, and types; `--values` additionally compares cell
values and row order. Structural validation alone does **not** prove that values
match. Pass the same `--delimiter`, `--encoding`, and `--all-strings` options used
for conversion when validating.

Example successful validation:

```text
PASS: row count
PASS: column names and order
PASS: column types
PASS: values and row order
```

### Errors and guarantees

- Exit code `0`: success (including intentionally skipped existing files).
- Exit code `1`: conversion/read failure or failed validation.
- Exit code `2`: invalid CLI arguments.
- Batch jobs continue after individual file failures and print a final summary.
- A complete temporary output is published atomically; failed writes do not
  replace existing outputs. Filesystems must support hard links for the default
  no-overwrite publication mode.
- Summary sizes are actual bytes. Small CSVs often become **larger** in Parquet
  because the format includes metadata; compression savings are not guaranteed.

## Development and example

```bash
uv sync --locked
uv run tabular-convert convert examples/sales.csv --output-dir /tmp/tabular-demo
uv run tabular-convert inspect /tmp/tabular-demo/sales.parquet
uv run tabular-convert validate examples/sales.csv /tmp/tabular-demo/sales.parquet --values
uv run pytest -q
uv build
```

Tests cover recursive mapping, dry-run behavior, overwrite protection, partial
batch failure, compression codecs, text preservation, and validation mismatches.

## Scope and limitations

Each file is loaded into memory; this version is intended for datasets that fit
in available RAM. Files need a header row and consistent column counts. Empty or
malformed CSVs fail with an error instead of being silently repaired. Type
inference can change the meaning of textual identifiers; use `--all-strings`
when that matters. Validation compares parsed data, not raw CSV formatting.
Partitioned datasets, streaming conversion, schema override files, and automatic
cleaning are outside this version's scope.

## Project page and assignment submission

The static project page is in `docs/index.html`. After pushing to GitHub, enable
**Settings → Pages → Deploy from a branch → main → /docs → Save**.
The expected URL is <https://golkelj.github.io/lecture-coach/>; confirm it is live
before submitting. Keep the repository public.

Create a plain-text `submission.txt` for Gradescope with these lines once the
repository and page are published and verified:

```text
option: cli
repo: https://github.com/golkelj/lecture-coach
page: https://golkelj.github.io/lecture-coach/
```
