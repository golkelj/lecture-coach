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


def main(argv=None):
    parser = argparse.ArgumentParser(description="Convert CSV datasets to Parquet locally.")
    commands = parser.add_subparsers(dest="command", required=True)
    convert = commands.add_parser("convert", help="Convert a CSV file")
    convert.add_argument("source", type=Path)
    args = parser.parse_args(argv)
    try:
        output = args.source.with_suffix(".parquet")
        rows = convert_file(args.source, output)
        print(f"Converted {args.source} -> {output} ({rows} rows)")
        return 0
    except (OSError, ValueError) as error:
        print(f"Error: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
