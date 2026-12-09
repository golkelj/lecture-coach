import pyarrow.parquet as pq
import pytest

from tabular_convert.cli import main
from tabular_convert.rules import check_csv, load_rules


@pytest.fixture
def contract(tmp_path):
    path = tmp_path / "rules.toml"
    path.write_text('''allow_extra_columns = false
[columns.id]
type = "string"
nullable = false
unique = true
pattern = "[0-9]{3}"
[columns.score]
type = "integer"
nullable = false
min = 0
max = 100
[columns.status]
allowed = ["active", "inactive"]
''')
    return path


def test_lint_conversion_and_validation(contract, tmp_path):
    source = tmp_path / "data.csv"
    source.write_text("id,score,status\n001,90,active\n002,100,inactive\n")
    args = ["--rules", str(contract)]
    assert main(["lint", str(source)] + args) == 0
    assert main(["convert", str(source)] + args) == 0
    output = source.with_suffix(".parquet")
    assert pq.read_table(output)["id"].to_pylist() == ["001", "002"]
    assert main(["validate", str(source), str(output), "--values"] + args) == 0


def test_violations_and_output_protection(contract, tmp_path, capsys):
    source = tmp_path / "data.csv"
    source.write_text("id,score,status\n001,101,unknown\n001,-1,active\nabc,,inactive\n004,oops,active\n")
    assert main(["lint", str(source), "--rules", str(contract)]) == 1
    text = capsys.readouterr().out
    for message in ("record 2", "exceeds max", "below min", "duplicate", "null is not allowed",
                    "not an allowed", "does not match", "expected an integer"):
        assert message in text
    output = source.with_suffix(".parquet")
    output.write_bytes(b"existing")
    assert main(["convert", str(source), "--rules", str(contract), "--overwrite"]) == 1
    assert output.read_bytes() == b"existing"
    output.unlink()
    assert main(["convert", str(source), "--rules", str(contract)]) == 1
    assert not output.exists()


@pytest.mark.parametrize("text", ["id,id,score\n", "id,score,extra\n", "id,score,status\n001,10\n",
                                     'id,score,status\n"unterminated,10,active'])
def test_bad_headers_and_records(contract, tmp_path, text):
    source = tmp_path / "data.csv"
    source.write_text(text)
    assert main(["lint", str(source), "--rules", str(contract)]) == 1


@pytest.mark.parametrize("rule", ['[columns.x]\ntype="mystery"', '[columns.x]\nnullable="no"',
                                  '[columns.x]\npattern="["', '[columns.x]\nunknown=true',
                                  '[columns.x]\nmin=1', '[columns.x]\nallowed=[1]',
                                  '[columns.x]\ntype="integer"\nmin=5\nmax=1',
                                  'unknown=true\n[columns.x]', 'columns = []'])
def test_bad_configuration(tmp_path, rule):
    path = tmp_path / "rules.toml"
    path.write_text(rule)
    with pytest.raises(ValueError):
        load_rules(path)


def test_types_nulls_and_unruled_columns(tmp_path):
    contract = tmp_path / "rules.toml"
    contract.write_text('''null_values = ["", "NA"]
[columns.day]
type = "date"
[columns.flag]
type = "boolean"
[columns.amount]
type = "number"
''')
    source = tmp_path / "data.csv"
    source.write_text("day,flag,amount,id\n2026-12-09,true,1.5e2,001\nNA,false,,002\n")
    table, issues = check_csv(source, load_rules(contract))
    assert not issues
    assert table["amount"].to_pylist() == [150.0, None]
    assert table["id"].to_pylist() == ["001", "002"]
    assert table["day"].null_count == 1
    source.write_text("day,flag,amount,id\n2026-02-30,yes,NaN,001\n")
    assert len(check_csv(source, load_rules(contract))[1]) == 3


def test_rules_conflict_and_dry_run(contract, tmp_path):
    source = tmp_path / "data.csv"
    source.write_text("invalid\n")
    assert main(["convert", str(source), "--rules", str(contract), "--all-strings"]) == 1
    assert main(["convert", str(source), "--rules", str(contract), "--dry-run"]) == 0
    assert not source.with_suffix(".parquet").exists()


def test_rule_batch_continues(contract, tmp_path):
    (tmp_path / "bad.csv").write_text("id,score,status\n001,101,active\n")
    (tmp_path / "good.csv").write_text("id,score,status\n001,99,active\n")
    assert main(["convert", str(tmp_path), "--rules", str(contract)]) == 1
    assert (tmp_path / "good.parquet").exists()
    assert not (tmp_path / "bad.parquet").exists()
