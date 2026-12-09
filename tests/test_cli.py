import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tabular_convert.cli import main


@pytest.fixture
def dataset(tmp_path):
    source = tmp_path / "sales.csv"
    source.write_text("item,quantity\napple,3\npear,\n", encoding="utf8")
    return source


def test_roundtrip_and_inspection(dataset, capsys):
    original = dataset.read_bytes()
    assert main(["convert", str(dataset)]) == 0
    output = dataset.with_suffix(".parquet")
    assert main(["validate", str(dataset), str(output), "--values"]) == 0
    assert main(["inspect", str(output)]) == 0
    assert "quantity\tint64\t1" in capsys.readouterr().out
    assert dataset.read_bytes() == original


def test_overwrite_is_explicit(dataset):
    output = dataset.with_suffix(".parquet")
    output.write_bytes(b"existing output")
    assert main(["convert", str(dataset)]) == 0
    assert output.read_bytes() == b"existing output"
    assert main(["convert", str(dataset), "--overwrite"]) == 0
    assert pq.read_table(output).num_rows == 2


def test_recursive_mapping_and_dry_run(dataset, tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "second.CSV").write_bytes(dataset.read_bytes())
    output = tmp_path / "output"
    args = ["convert", str(tmp_path), "--output-dir", str(output)]
    assert main(args + ["--recursive", "--dry-run"]) == 0
    assert not output.exists()
    assert main(args) == 0
    assert (output / "sales.parquet").exists()
    assert not (output / "nested").exists()
    assert main(args + ["--recursive"]) == 0
    assert (output / "nested/second.parquet").exists()


def test_failed_conversion_preserves_existing_output(tmp_path):
    source = tmp_path / "broken.csv"
    source.write_text("a,b\n1,2,3\n")
    output = source.with_suffix(".parquet")
    output.write_bytes(b"keep me")
    assert main(["convert", str(source), "--overwrite"]) == 1
    assert output.read_bytes() == b"keep me"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["broken.csv", "broken.parquet"]


def test_batch_continues_after_failure(dataset):
    (dataset.parent / "broken.csv").write_text("a,b\n1,2,3\n")
    assert main(["convert", str(dataset.parent)]) == 1
    assert dataset.with_suffix(".parquet").exists()


@pytest.mark.parametrize("compression", ["zstd", "gzip", "snappy", "none"])
def test_compression(dataset, compression):
    assert main(["convert", str(dataset), "--compression", compression]) == 0
    column = pq.ParquetFile(dataset.with_suffix(".parquet")).metadata.row_group(0).column(0)
    assert column.compression == ("UNCOMPRESSED" if compression == "none" else compression.upper())


def test_custom_csv_and_string_preservation(tmp_path):
    source = tmp_path / "codes.csv"
    source.write_bytes("id;city\n001;Montréal\n".encode("latin1"))
    options = ["--delimiter", ";", "--encoding", "latin1", "--all-strings"]
    assert main(["convert", str(source)] + options) == 0
    output = source.with_suffix(".parquet")
    assert pq.read_table(output)["id"].to_pylist() == ["001"]
    assert main(["validate", str(source), str(output), "--values"] + options) == 0


def test_validation_detects_changed_values(dataset):
    assert main(["convert", str(dataset)]) == 0
    output = dataset.with_suffix(".parquet")
    pq.write_table(pa.table({"item": ["orange", "pear"], "quantity": [3, None]}), output)
    assert main(["validate", str(dataset), str(output)]) == 0
    assert main(["validate", str(dataset), str(output), "--values"]) == 1


def test_validation_detects_schema_and_row_mismatch(dataset):
    output = dataset.with_suffix(".parquet")
    pq.write_table(pa.table({"other": [1]}), output)
    assert main(["validate", str(dataset), str(output)]) == 1


def test_collision_rejected_before_writing(dataset):
    (dataset.parent / "other.csv").write_bytes(dataset.read_bytes())
    (dataset.parent / "other.parquet").symlink_to(dataset.with_suffix(".parquet"))
    assert main(["convert", str(dataset.parent)]) == 1
    assert not dataset.with_suffix(".parquet").exists()


def test_missing_or_empty_inputs(tmp_path):
    assert main(["convert", str(tmp_path / "missing.csv")]) == 1
    assert main(["convert", str(tmp_path)]) == 1
    empty = tmp_path / "empty.csv"
    empty.touch()
    assert main(["convert", str(empty)]) == 1


def test_invalid_delimiter(dataset):
    with pytest.raises(SystemExit) as error:
        main(["convert", str(dataset), "--delimiter", "||"])
    assert error.value.code == 2
