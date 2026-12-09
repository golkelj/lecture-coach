"""Command-line interface for tabular-convert."""

import argparse
import os
from pathlib import Path
import tempfile

import pyarrow.csv as csv
import pyarrow.parquet as pq


def convert_file(source, destination, *, overwrite=False, compression="zstd", delimiter=","):
    """Publish a completed Parquet file atomically; never alter the source."""
    if source.resolve() == destination.resolve():
        raise ValueError("Source and destination must differ")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Output already exists: {destination}")
    table = csv.read_csv(source, parse_options=csv.ParseOptions(delimiter=delimiter))
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(suffix=".parquet", dir=destination.parent)
    os.close(fd)
    try:
        pq.write_table(table, temporary, compression=compression)
        if overwrite:
            os.replace(temporary, destination)
        else:
            # A hard link publishes without a race that could overwrite another file.
            os.link(temporary, destination)
        return table.num_rows
    finally:
        Path(temporary).unlink(missing_ok=True)


def conversion_plan(source, output_dir=None, recursive=False):
    if not source.exists():
        raise ValueError(f"Input does not exist: {source}")
    if source.is_file():
        if source.suffix.lower() != ".csv":
            raise ValueError("Input file must have a .csv extension")
        files = [source]
        root = source.parent
    else:
        root = source
        files = sorted(p for p in (source.rglob("*") if recursive else source.iterdir())
                       if p.is_file() and not p.is_symlink() and p.suffix.lower() == ".csv")
    if not files:
        raise ValueError(f"No CSV files found in {source}")
    plan = [(p, (output_dir / p.relative_to(root) if output_dir else p).with_suffix(".parquet"))
            for p in files]
    targets = [str(destination.resolve()) for _, destination in plan]
    if len(set(targets)) != len(targets):
        raise ValueError("Multiple CSV files map to the same output filename")
    return plan


def run_conversion(args):
    failures = 0
    for source, destination in conversion_plan(args.source, args.output_dir, args.recursive):
        if destination.exists() and not args.overwrite:
            print(f"Skipped existing output: {destination}")
            continue
        if args.dry_run:
            print(f"Would convert {source} -> {destination}")
            continue
        try:
            rows = convert_file(source, destination, overwrite=args.overwrite)
            print(f"Converted {source} -> {destination} ({rows} rows)")
        except (OSError, ValueError) as error:
            failures += 1
            print(f"Failed {source}: {error}")
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Convert CSV datasets to Parquet locally.")
    commands = parser.add_subparsers(dest="command", required=True)
    convert = commands.add_parser("convert", help="Convert a CSV file or folder")
    convert.add_argument("source", type=Path)
    convert.add_argument("--output-dir", type=Path)
    convert.add_argument("--recursive", action="store_true")
    convert.add_argument("--dry-run", action="store_true")
    convert.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        return run_conversion(args)
    except (OSError, ValueError) as error:
        print(f"Error: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
