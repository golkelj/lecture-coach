"""Explicit data contracts: no inference, generated code, or automatic repairs."""

import csv
from datetime import date
import math
import re
try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 uses the TOML parser backport.
    import tomli as tomllib

import pyarrow as pa


TYPES = {"string": pa.string(), "integer": pa.int64(), "number": pa.float64(),
         "boolean": pa.bool_(), "date": pa.date32()}
KEYS = {"type", "nullable", "unique", "min", "max", "allowed", "pattern"}


def load_rules(path):
    with path.open("rb") as handle:
        rules = tomllib.load(handle)
    unknown = set(rules) - {"columns", "null_values", "allow_extra_columns"}
    if unknown:
        raise ValueError(f"Unknown rules settings: {sorted(unknown)}")
    columns = rules.get("columns")
    if not isinstance(columns, dict) or not columns:
        raise ValueError("Rules must define at least one [columns.NAME] table")
    if type(rules.get("allow_extra_columns", True)) is not bool:
        raise ValueError("allow_extra_columns must be true or false")
    nulls = rules.get("null_values", [""])
    if not isinstance(nulls, list) or not all(isinstance(v, str) for v in nulls):
        raise ValueError("null_values must be a list of strings")
    for name, spec in columns.items():
        if not isinstance(spec, dict) or set(spec) - KEYS:
            raise ValueError(f"Invalid or unknown rules for {name}")
        kind = spec.get("type", "string")
        if not isinstance(kind, str) or kind not in TYPES:
            raise ValueError(f"Unsupported type for {name}: {kind}")
        for key in ("nullable", "unique"):
            if key in spec and type(spec[key]) is not bool:
                raise ValueError(f"{name}.{key} must be true or false")
        for key in ("min", "max"):
            if key in spec and (kind not in {"integer", "number"}
                                or type(spec[key]) not in (int, float)
                                or not math.isfinite(spec[key])):
                raise ValueError(f"{name}.{key} requires a finite numeric bound and numeric type")
        if "min" in spec and "max" in spec and spec["min"] > spec["max"]:
            raise ValueError(f"{name}: min must not exceed max")
        if "pattern" in spec:
            if kind != "string" or not isinstance(spec["pattern"], str):
                raise ValueError(f"{name}.pattern requires a string type and regex")
            try:
                re.compile(spec["pattern"])
            except re.error as error:
                raise ValueError(f"Invalid pattern for {name}: {error}") from error
        if "allowed" in spec:
            if not isinstance(spec["allowed"], list) or not spec["allowed"]:
                raise ValueError(f"{name}.allowed must be a nonempty list of strings")
            if not all(isinstance(v, str) for v in spec["allowed"]):
                raise ValueError(f"{name}.allowed values must be quoted strings")
            for value in spec["allowed"]:
                parse_value(value, kind)
    return rules


def parse_value(raw, kind):
    if kind == "integer":
        if not re.fullmatch(r"[+-]?[0-9]+", raw):
            raise ValueError("expected an integer")
        value = int(raw)
        if not -(2**63) <= value < 2**63:
            raise ValueError("integer outside signed 64-bit range")
        return value
    if kind == "number":
        if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", raw):
            raise ValueError("expected a finite number")
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError("expected a finite number")
        return value
    if kind == "boolean":
        if raw not in ("true", "false"):
            raise ValueError("expected true or false (lowercase)")
        return raw == "true"
    if kind == "date":
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
            raise ValueError("expected YYYY-MM-DD")
        return date.fromisoformat(raw)
    return raw


def check_csv(source, rules, *, delimiter=",", encoding="utf8"):
    """Return (typed table or None, diagnostics). Row numbers are CSV records."""
    issues = []
    columns = rules["columns"]
    nulls = rules.get("null_values", [""])
    with source.open(encoding=encoding, newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter, strict=True)
        try:
            names = next(reader, [])
            if not names:
                return None, ["record 1: missing header"]
            names[0] = names[0].lstrip("\ufeff")
            if len(set(names)) != len(names) or any(not name for name in names):
                return None, ["record 1: header names must be nonempty and unique"]
            for name in columns:
                if name not in names:
                    issues.append(f"record 1: missing required column {name!r}")
            if not rules.get("allow_extra_columns", True):
                for name in names:
                    if name not in columns:
                        issues.append(f"record 1: unexpected column {name!r}")
            if issues:
                return None, issues
            values = {name: [] for name in names}
            seen = {name: set() for name in names}
            for row_number, row in enumerate(reader, 2):
                if len(row) != len(names):
                    issues.append(f"record {row_number}: expected {len(names)} fields, found {len(row)}")
                    continue
                for name, raw in zip(names, row):
                    spec = columns.get(name, {})
                    kind = spec.get("type", "string")
                    prefix = f"record {row_number}, column {name!r}"
                    if raw in nulls:
                        values[name].append(None)
                        if not spec.get("nullable", True):
                            issues.append(f"{prefix}: null is not allowed")
                        continue
                    try:
                        value = parse_value(raw, kind)
                    except ValueError as error:
                        issues.append(f"{prefix}: {error}; got {raw!r}")
                        continue
                    values[name].append(value)
                    if "min" in spec and value < spec["min"]:
                        issues.append(f"{prefix}: value {raw!r} is below min {spec['min']}")
                    if "max" in spec and value > spec["max"]:
                        issues.append(f"{prefix}: value {raw!r} exceeds max {spec['max']}")
                    if "allowed" in spec and raw not in spec["allowed"]:
                        issues.append(f"{prefix}: {raw!r} is not an allowed value")
                    if "pattern" in spec and re.fullmatch(spec["pattern"], raw) is None:
                        issues.append(f"{prefix}: {raw!r} does not match pattern")
                    if spec.get("unique"):
                        if value in seen[name]:
                            issues.append(f"{prefix}: duplicate value {raw!r}")
                        seen[name].add(value)
        except csv.Error as error:
            issues.append(f"CSV syntax error near physical line {reader.line_num}: {error}")
    if issues:
        return None, issues
    arrays = [pa.array(values[name], type=TYPES[columns.get(name, {}).get("type", "string")])
              for name in names]
    return pa.Table.from_arrays(arrays, names=names), []


def checked_table(source, rules, **options):
    table, issues = check_csv(source, rules, **options)
    if issues:
        raise ValueError(f"{len(issues)} rule violation(s):\n" + "\n".join(issues[:20])
                         + ("\nOnly the first 20 shown; run lint for all violations." if len(issues) > 20 else ""))
    return table
