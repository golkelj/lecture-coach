"""Command-line interface for tabular-convert."""

import argparse
import os
from pathlib import Path
import tempfile
import sys

import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.parquet as pq


def read_csv(source, *, delimiter=",", encoding="utf8", all_strings=False):
    options = csv.ConvertOptions(auto_dict_encode=False)
    if all_strings:
        # Discover names with the same parser, then override all inferred types.
        with csv.open_csv(source, read_options=csv.ReadOptions(encoding=encoding),
                          parse_options=csv.ParseOptions(delimiter=delimiter)) as reader:
            options = csv.ConvertOptions(column_types={name: pa.string() for name in reader.schema.names})
    return csv.read_csv(source, read_options=csv.ReadOptions(encoding=encoding),
                        parse_options=csv.ParseOptions(delimiter=delimiter), convert_options=options)


def convert_file(source, destination, *, overwrite=False, compression="zstd", delimiter=",",
                 encoding="utf8", all_strings=False):
    """Publish a completed Parquet file atomically; never alter the source."""
    if source.resolve() == destination.resolve():
        raise ValueError("Source and destination must differ")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Output already exists: {destination}")
    table = read_csv(source, delimiter=delimiter, encoding=encoding, all_strings=all_strings)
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
    failures = converted = skipped = planned = rows_total = input_bytes = output_bytes = 0
    for source, destination in conversion_plan(args.source, args.output_dir, args.recursive):
        if destination.exists() and not args.overwrite:
            skipped += 1
            print(f"Skipped existing output: {destination}")
            continue
        if args.dry_run:
            planned += 1
            print(f"Would convert {source} -> {destination}")
            continue
        try:
            rows = convert_file(source, destination, overwrite=args.overwrite,
                                compression=args.compression, delimiter=args.delimiter,
                                encoding=args.encoding, all_strings=args.all_strings)
            converted += 1
            rows_total += rows
            input_bytes += source.stat().st_size
            output_bytes += destination.stat().st_size
            print(f"Converted {source} -> {destination} ({rows} rows)")
        except (OSError, ValueError, pa.ArrowException) as error:
            failures += 1
            print(f"Failed {source}: {error}", file=sys.stderr)
    print(f"Summary: {converted} converted, {skipped} skipped, {failures} failed, {planned} planned")
    if converted:
        print(f"Rows: {rows_total}; CSV bytes: {input_bytes}; Parquet bytes: {output_bytes}")
    return 1 if failures else 0


def delimiter_value(value):
    value = "\t" if value == "\\t" else value
    if len(value) != 1 or not 0 < ord(value) < 128 or value in "\r\n":
        raise argparse.ArgumentTypeError("Delimiter must be one ASCII character (or \\t)")
    return value


def csv_arguments(parser):
    parser.add_argument("--delimiter", type=delimiter_value, default=",")
    parser.add_argument("--encoding", default="utf8")
    parser.add_argument("--all-strings", action="store_true", help="Preserve text such as zero-prefixed IDs")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Convert CSV datasets to Parquet locally.")
    commands = parser.add_subparsers(dest="command", required=True)
    convert = commands.add_parser("convert", help="Convert a CSV file or folder")
    convert.add_argument("source", type=Path)
    convert.add_argument("--output-dir", type=Path)
    convert.add_argument("--recursive", action="store_true")
    convert.add_argument("--dry-run", action="store_true")
    convert.add_argument("--overwrite", action="store_true")
    convert.add_argument("--compression", choices=["zstd", "snappy", "gzip", "none"], default="zstd")
    csv_arguments(convert)
    args = parser.parse_args(argv)
    try:
        return run_conversion(args)
    except (OSError, ValueError, LookupError, pa.ArrowException) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
