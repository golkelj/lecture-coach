# tabular-convert

Data quality is essential: reliable analysis starts with explicit expectations for
the data it uses. **tabular-convert acts like a linter for tabular data**, checking
user-defined rules for types, missing values, ranges, categories, and uniqueness
before converting CSV to Parquet. Hard rules control the workflow—no AI agent
decides how to interpret or repair your data, and no API key is needed.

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

### Define your data contract

Save a TOML rules file such as `rules.toml`:

```toml
allow_extra_columns = false
null_values = [""]

[columns.student_id]
type = "string"
nullable = false
unique = true
pattern = "[0-9]{5}"

[columns.score]
type = "integer"
nullable = false
min = 0
max = 100

[columns.status]
type = "string"
nullable = false
allowed = ["enrolled", "completed"]
```

### Lint, then convert

```bash
uv run tabular-convert lint students.csv --rules rules.toml
uv run tabular-convert convert students.csv --rules rules.toml
uv run tabular-convert validate students.csv students.parquet --rules rules.toml --values
```

`lint` reports every violation with the CSV record and column, and writes nothing:

```text
students.csv: record 2, column 'score': value '105' exceeds max 100
FAIL: 1 violation(s)
```

`convert --rules` checks the same contract before creating an output. A failed
check leaves any existing output intact, even with `--overwrite`. Valid rows are
not silently salvaged from an invalid file. In batch mode, valid files still
convert while invalid files are reported, and the command exits with code `1`.
Use `--rules` on validation too, so it uses the same declared types.

The included `examples/rules.toml` is a working contract for `examples/sales.csv`:

```bash
uv run tabular-convert lint examples/sales.csv --rules examples/rules.toml
```

### Rule reference and exact behavior

| Setting | Meaning |
| --- | --- |
| `type` | `string` (default), `integer` (signed 64-bit), `number` (finite float64), `boolean`, or `date` |
| `nullable` | Whether nulls are allowed; defaults to `true` |
| `unique` | Reject repeated non-null values after parsing; defaults to `false` |
| `min`, `max` | Inclusive numeric bounds; only for integer/number columns |
| `allowed` | Nonempty list of quoted strings; exact, case-sensitive CSV text matches |
| `pattern` | Full-match Python regular expression for string columns |
| `null_values` | Top-level list of exact text null markers; defaults to `[""]` |
| `allow_extra_columns` | Top-level boolean; defaults to `true` |

Every column named in the contract must exist, even if it is nullable. Headers
must be nonempty and unique. Extra columns are preserved as strings when allowed.
Nulls bypass type, range, pattern, allowed-value, and uniqueness checks; set
`nullable = false` if every record must have a valid value.

With rules, types are **declared, never inferred**. Booleans accept only `true`
and `false`; dates require a valid `YYYY-MM-DD`; numbers reject NaN and infinity.
Whitespace is not stripped, categories are not renamed, and missing values are
not filled. Integer conversion intentionally removes leading zeroes; use
`type = "string"` for identifiers. Numbers use float64 rather than exact decimal
arithmetic. `--all-strings` and `--rules` cannot be combined.

Diagnostic record numbers count the header as record 1; quoted multiline fields
can make record numbers differ from physical file lines. Invalid rules and unknown
settings fail explicitly rather than being ignored. Rules apply per input file,
so uniqueness is not checked across separate CSVs. A passing lint means the data
satisfies the configured checks, not that it is correct in every possible sense.

### Convert a file without a contract

```bash
uv run tabular-convert convert data.csv
```

Creates `data.parquet` beside the CSV using Zstandard compression. The source is
never edited. Existing outputs are skipped unless you pass `--overwrite`.
Without `--rules`, conversion retains PyArrow's type inference and does not run
the data-quality checks. Supply a contract for the rule-driven workflow.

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
They check rule-file syntax if supplied, but do not lint the data. Use `lint`
to check records before conversion. Existing outputs skipped by conversion are
not linted either.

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
for conversion when validating, or the same `--rules` contract.

Example successful validation:

```text
PASS: row count
PASS: column names and order
PASS: column types
PASS: values and row order
```

### Errors and guarantees

- Exit code `0`: success (including intentionally skipped existing files).
- Exit code `1`: rule violation, invalid rules file, conversion/read failure, or failed validation.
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
uv run tabular-convert lint examples/sales.csv --rules examples/rules.toml
uv run tabular-convert convert examples/sales.csv --rules examples/rules.toml --output-dir /tmp/tabular-demo
uv run tabular-convert inspect /tmp/tabular-demo/sales.parquet
uv run tabular-convert validate examples/sales.csv /tmp/tabular-demo/sales.parquet --rules examples/rules.toml --values
uv run pytest -q
uv build
```

Tests cover recursive mapping, dry-run behavior, overwrite protection, partial
batch failure, compression codecs, text preservation, and validation mismatches.
Rule tests cover type enforcement, bounds, nulls, duplicate values, categories,
patterns, malformed contracts, invalid rows, and blocked conversions.

### Keeping data rules reproducible

Commit your TOML rules alongside your project code so changes to data expectations
can be reviewed in Git. Use the same rules file for linting, conversion, and
validation; changing the contract between steps can produce different results.

## Scope and limitations

Each file is loaded into memory; this version is intended for datasets that fit
in available RAM. Files need a header row and consistent column counts. Empty or
malformed CSVs fail with an error instead of being silently repaired. Type
inference can change the meaning of textual identifiers; use `--all-strings`
when that matters. Validation compares parsed data, not raw CSV formatting.
Use a rules file for explicit types and deterministic checks. Partitioned datasets,
streaming conversion, arbitrary transformation scripts, and automatic cleaning
are outside this version's scope. Rules are configuration, not executable code;
the tool does not call an AI model at runtime.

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
