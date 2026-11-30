#!/usr/bin/env python3
"""QAlprit Web Capture.

Walks a web portal through a fixed list of steps and saves a screenshot at each
marked point. The same steps repeat once per CSV row, so a search field can be
filled with a different value on every pass.

Login happens once and the session is saved to a file, so later runs skip it
until the session expires. Login tries SSO with the email from .env first. If
the identity provider asks for a password, MFA or anything else the script
cannot answer, the browser stays open for the person to sign in by hand, and
the run continues once the portal shows its signed-in page.

With a `compare:` block, the values read by `extract` steps are checked
against a result set CSV, and the report shows which records and fields differ.

Usage:
    python web_capture.py --config capture.yaml
    python web_capture.py --config capture.yaml --check
    python web_capture.py --config capture.yaml --rows 1-3 --fresh-login
    python web_capture.py --config capture.yaml --report        # rebuild the latest report

See README.md for the config format.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin

import yaml

__version__ = "0.2.0"

REPORT_TEMPLATE = Path(__file__).resolve().parent / "report_template.html"

VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
SECRET_NAME_RE = re.compile(r"(PASS|SECRET|TOKEN|API_?KEY|OTP|PIN)", re.IGNORECASE)

ACTIONS = (
    "goto", "click", "fill", "type", "press", "select", "check", "uncheck",
    "hover", "scroll", "wait_for", "wait_for_url", "wait", "screenshot",
    "extract", "if_visible",
)
STEP_OPTIONS = {
    "value", "selector", "name", "full_page", "mask", "optional", "timeout",
    "then", "else", "attribute", "all", "state", "delay", "secret", "settle",
}
LOCATOR_KEYS = ("role", "label", "placeholder", "text", "test_id", "title", "alt", "css")
LOGIN_MODES = ("auto", "sso", "manual", "none")

DEFAULT_EMAIL_FIELDS = (
    "input[type=email], input[name=loginfmt], input[name=identifier], "
    "input[name=username], input[name=email], input[autocomplete=username]"
)
DEFAULT_PASSWORD_FIELDS = "input[type=password]"


class CaptureError(Exception):
    """A problem the person running the tool needs to fix or know about."""


# --------------------------------------------------------------------------
# Config, .env, CSV and variables
# --------------------------------------------------------------------------

def load_env_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines. Comments, blank lines and `export ` are allowed."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def substitute(value: Any, variables: dict[str, Any], where: str = "") -> Any:
    """Replace ${NAME} in every string inside value. Unknown names fail."""
    if isinstance(value, str):
        def repl(match: re.Match) -> str:
            name = match.group(1)
            if name not in variables:
                raise CaptureError(
                    f"{where or 'config'}: ${{{name}}} is not set. Add it to .env "
                    f"or as a column in the CSV."
                )
            return str(variables[name])
        return VAR_RE.sub(repl, value)
    if isinstance(value, list):
        return [substitute(item, variables, where) for item in value]
    if isinstance(value, dict):
        return {key: substitute(item, variables, where) for key, item in value.items()}
    return value


def mask_text(text: str, secrets: list[str]) -> str:
    for secret in sorted(secrets, key=len, reverse=True):
        if secret and len(secret) >= 3:
            text = text.replace(secret, "***")
    return text


def slug(text: str, fallback: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-.")
    return cleaned[:80] or fallback


def parse_row_selection(spec: str | None, total: int) -> list[int]:
    """'2,5-7' -> [1, 4, 5, 6] (0-based). None means every row."""
    if not spec:
        return list(range(total))
    picked: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, _, end_s = part.partition("-")
            start, end = int(start_s), int(end_s)
        else:
            start = end = int(part)
        if start < 1 or end > total or start > end:
            raise CaptureError(f"--rows {spec}: the CSV has {total} rows (numbered from 1).")
        picked.extend(range(start - 1, end))
    return sorted(set(picked))


def load_rows(csv_path: Path | None) -> list[dict[str, str]]:
    if csv_path is None:
        return [{}]
    if not csv_path.is_file():
        raise CaptureError(f"CSV file not found: {csv_path}")
    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        rows = [
            {key.strip(): (value or "").strip() for key, value in row.items() if key}
            for row in csv.DictReader(handle)
        ]
    rows = [row for row in rows if any(row.values())]
    if not rows:
        raise CaptureError(f"{csv_path} has a header but no data rows.")
    return rows


def parse_step(step: Any, where: str) -> tuple[str, Any, dict[str, Any]]:
    if not isinstance(step, dict):
        raise CaptureError(f"{where}: each step must be a mapping such as `- click: \"#save\"`.")
    found = [key for key in step if key in ACTIONS]
    if len(found) != 1:
        raise CaptureError(
            f"{where}: a step needs exactly one action ({', '.join(ACTIONS)}). Found: {list(step)}"
        )
    action = found[0]
    options = {key: value for key, value in step.items() if key != action}
    unknown = set(options) - STEP_OPTIONS
    if unknown:
        raise CaptureError(f"{where}: unknown option(s) {sorted(unknown)} on `{action}`.")
    return action, step[action], options


def validate_steps(steps: Any, where: str = "steps") -> None:
    if not isinstance(steps, list) or not steps:
        raise CaptureError(f"{where}: needs a list of steps.")
    for index, step in enumerate(steps, 1):
        label = f"{where}[{index}]"
        action, target, options = parse_step(step, label)
        if action in ("fill", "type", "select") and "value" not in options:
            raise CaptureError(f"{label}: `{action}` needs a `value`.")
        if action == "extract" and "selector" not in options:
            raise CaptureError(f"{label}: `extract` needs a `selector` to read from.")
        if action == "if_visible":
            validate_steps(options.get("then") or [{"wait": 0}], f"{label}.then")
            if options.get("else"):
                validate_steps(options["else"], f"{label}.else")


def load_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise CaptureError(f"Config file not found: {path}")
    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(config, dict):
        raise CaptureError(f"{path}: the top level must be a mapping.")
    if not config.get("base_url"):
        raise CaptureError(f"{path}: set `base_url`, the portal's address.")
    validate_steps(config.get("steps"))
    login = config.setdefault("login", {})
    mode = login.setdefault("mode", "auto")
    if mode not in LOGIN_MODES:
        raise CaptureError(f"login.mode must be one of {LOGIN_MODES}, not {mode!r}.")
    if mode != "none":
        rule = login.get("logged_in_when") or {}
        if not (rule.get("selector") or rule.get("url_contains")):
            raise CaptureError(
                "login.logged_in_when needs a `selector` or `url_contains` that only "
                "shows after sign-in, so the tool knows when login has finished."
            )
        if login.get("sso_steps"):
            validate_steps(login["sso_steps"], "login.sso_steps")
    return config


class Settings:
    """Resolved paths and variables for one run."""

    def __init__(self, config_path: Path, args: argparse.Namespace):
        self.config_path = config_path.resolve()
        self.base_dir = self.config_path.parent
        raw = load_config(self.config_path)

        env_path = Path(args.env) if args.env else self.base_dir / ".env"
        self.env = {**load_env_file(env_path), **{k: v for k, v in os.environ.items() if k.isupper()}}

        # Top level values may use ${ENV} but not CSV columns.
        steps = raw.pop("steps")
        raw_label = (raw.get("data") or {}).pop("label", None)
        self.config = substitute(raw, self.env, "config")
        self.raw_steps = steps
        self.login = self.config["login"]
        if args.login:
            self.login["mode"] = args.login
        self.mode = self.login["mode"]
        self.base_url = str(self.config["base_url"]).rstrip("/") + "/"
        self.headless = bool(args.headless or self.config.get("headless", False))
        self.timeout_ms = int(float(self.config.get("timeout", 15)) * 1000)

        data = self.config.get("data") or {}
        csv_value = args.csv or data.get("csv")
        self.csv_path = self.resolve(csv_value) if csv_value else None
        self.label_template = raw_label or "row-${row}"
        secret_columns = set(data.get("secret_columns") or [])
        self.rows = load_rows(self.csv_path)
        self.selected = parse_row_selection(args.rows, len(self.rows))

        session = self.config.get("session") or {}
        self.session_file = self.resolve(session.get("file", "auth/session.json"))
        self.session_max_age_h = float(session.get("max_age_hours", 8))

        self.output_root = self.resolve(self.config.get("output_dir", "captures"))

        self.secret_columns = secret_columns
        self.secrets = [v for k, v in self.env.items() if SECRET_NAME_RE.search(k) and v]
        for row in self.rows:
            for key, value in row.items():
                if value and (key in secret_columns or SECRET_NAME_RE.search(key)):
                    self.secrets.append(value)

        self.compare: Comparison | None = None
        if self.config.get("compare"):
            self.compare = Comparison(self.config["compare"], self)

    def resolve(self, value: str | Path) -> Path:
        path = Path(value).expanduser()
        return path if path.is_absolute() else (self.base_dir / path).resolve()

    def row_variables(self, index: int, run_id: str) -> dict[str, Any]:
        return {**self.env, **self.rows[index], "row": index + 1, "run_id": run_id}

    def row_steps(self, index: int, run_id: str) -> tuple[str, list[dict]]:
        variables = self.row_variables(index, run_id)
        where = f"CSV row {index + 1}" if self.csv_path else "steps"
        steps = substitute(self.raw_steps, variables, where)
        label = slug(substitute(self.label_template, variables, f"{where} label"), f"row-{index + 1}")
        return label, steps

    @property
    def landing_file(self) -> Path:
        return self.session_file.with_name(self.session_file.stem + ".landing.json")

    def landing_url(self) -> str | None:
        """The page the last sign-in ended on, used to test a saved session."""
        try:
            return json.loads(self.landing_file.read_text(encoding="utf-8")).get("landing_url")
        except (OSError, ValueError):
            return None

    def session_is_fresh(self) -> bool:
        if not self.session_file.is_file():
            return False
        age_h = (time.time() - self.session_file.stat().st_mtime) / 3600
        return age_h < self.session_max_age_h


# --------------------------------------------------------------------------
# Comparing captured values with a result set
# --------------------------------------------------------------------------

FIELD_TYPES = ("text", "date", "number", "phone", "email", "address")
RULE_KEYS = {"column", "type", "ignore_case", "remove", "contains", "day_first", "label"}
# Checked in order. The first pattern that matches the field name sets its type.
TYPE_HINTS = (
    (re.compile(r"e_?mail", re.I), "email"),
    (re.compile(r"phone|mobile|cell|tel\b|fax", re.I), "phone"),
    (re.compile(r"birth|dob|date|_on$|_at$", re.I), "date"),
    (re.compile(r"address|addr|street|postal|postcode|zip", re.I), "address"),
    (re.compile(r"amount|balance|total|price|qty|quantity|count|limit", re.I), "number"),
)
CASELESS_HINT = re.compile(r"status|state|type|category|province|country|city", re.I)
MONTHS = {name: number for number, names in enumerate((
    ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
    ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
    ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"), ("dec", "december"),
), 1) for name in names}
ADDRESS_WORDS = {
    "street": "st", "avenue": "ave", "road": "rd", "drive": "dr", "boulevard": "blvd",
    "court": "ct", "crescent": "cres", "place": "pl", "lane": "ln", "terrace": "terr",
    "highway": "hwy", "parkway": "pkwy", "square": "sq", "suite": "ste", "apartment": "apt",
    "north": "n", "south": "s", "east": "e", "west": "w",
}
EMAIL_RE = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
RESULTS = ("match", "cleaned", "mismatch", "missing", "unchecked")


def infer_type(name: str) -> str:
    for pattern, kind in TYPE_HINTS:
        if pattern.search(name):
            return kind
    return "text"


def parse_date(text: str, day_first: bool = False) -> str | None:
    """Find one date in text and return it as YYYY-MM-DD, or None."""
    lowered = text.lower()
    found = re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", lowered)
    if found:
        year, month, day = (int(g) for g in found.groups())
    else:
        found = re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b", lowered)
        if found:
            first, second, year = (int(g) for g in found.groups())
            if year < 100:
                year += 2000 if year < 50 else 1900
            month, day = (second, first) if (day_first or first > 12) else (first, second)
        else:
            found = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3,9})\.?,?\s+(\d{4})\b", lowered)
            if found and found.group(2) in MONTHS:
                day, month, year = int(found.group(1)), MONTHS[found.group(2)], int(found.group(3))
            else:
                found = re.search(r"\b([a-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", lowered)
                if not (found and found.group(1) in MONTHS):
                    return None
                month, day, year = MONTHS[found.group(1)], int(found.group(2)), int(found.group(3))
    try:
        return datetime(year, month, day).strftime("%Y-%m-%d")
    except ValueError:
        return None


class FieldRule:
    """How one captured field is checked against its expected column."""

    def __init__(self, name: str, spec: Any, where: str):
        if spec is None or spec is True:
            spec = {}
        if isinstance(spec, str):
            spec = {"type": spec}
        if not isinstance(spec, dict):
            raise CaptureError(f"{where}: give a type such as `date`, or a mapping of options.")
        unknown = set(spec) - RULE_KEYS
        if unknown:
            raise CaptureError(f"{where}: unknown option(s) {sorted(unknown)}. Use {sorted(RULE_KEYS)}.")
        self.name = name
        self.column = str(spec.get("column") or name)
        self.label = str(spec.get("label") or name.replace("_", " ").strip().capitalize())
        self.type = str(spec.get("type") or infer_type(name))
        if self.type not in FIELD_TYPES:
            raise CaptureError(f"{where}: type must be one of {', '.join(FIELD_TYPES)}, not {self.type!r}.")
        default_caseless = self.type in ("email", "address") or bool(CASELESS_HINT.search(name))
        self.ignore_case = bool(spec.get("ignore_case", default_caseless))
        self.contains = bool(spec.get("contains", False))
        self.day_first = bool(spec.get("day_first", False))
        remove = spec.get("remove") or []
        if isinstance(remove, str):
            remove = [remove]
        self.remove = []
        for pattern in remove:
            try:
                self.remove.append(re.compile(str(pattern), re.IGNORECASE))
            except re.error as exc:
                raise CaptureError(f"{where}.remove: {pattern!r} is not a valid pattern ({exc}).") from None

    def normalise(self, value: str) -> str:
        text = unicodedata.normalize("NFKC", value or "")
        for pattern in self.remove:
            text = pattern.sub(" ", text)
        text = " ".join(text.split())
        if self.type == "date":
            text = parse_date(text, self.day_first) or text
        elif self.type == "phone":
            parts = re.split(r"#|\bext\.?|\bx(?=\s*\d)", text, maxsplit=1, flags=re.I)
            main, ext = parts[0], (parts[1] if len(parts) > 1 else "")
            digits = re.sub(r"\D", "", main)
            if len(digits) == 11 and digits.startswith("1"):
                digits = digits[1:]
            ext_digits = re.sub(r"\D", "", ext)
            text = digits + (f"#{ext_digits}" if ext_digits else "") if digits else text
        elif self.type == "email":
            found = EMAIL_RE.search(text)
            text = found.group(0) if found else text
        elif self.type == "address":
            words = re.sub(r"[.,;#]", " ", text.lower()).split()
            text = " ".join(ADDRESS_WORDS.get(word, word) for word in words)
        elif self.type == "number":
            cleaned = re.sub(r"[^\d.\-]", "", text.replace(",", ""))
            try:
                text = format(Decimal(cleaned).normalize(), "f")
            except (InvalidOperation, ValueError):
                pass
        return text.lower() if self.ignore_case else text

    def check(self, expected: str, captured: str) -> tuple[str, str, str]:
        """Return (result, expected as compared, captured as compared)."""
        expected = " ".join((expected or "").split())
        captured = " ".join((captured or "").split())
        if not expected:
            return "unchecked", "", ""
        if not captured:
            return "missing", "", ""
        if expected == captured:
            return "match", expected, captured
        want, got = self.normalise(expected), self.normalise(captured)
        if want == got or (self.contains and want and want in got):
            return "cleaned", want, got
        return "mismatch", want, got


def extract_names(steps: Any) -> list[str]:
    names: list[str] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        if "extract" in step:
            names.append(str(step["extract"]))
        for branch in ("then", "else"):
            names.extend(extract_names(step.get(branch)))
    return list(dict.fromkeys(names))


class Comparison:
    """The `compare:` block: a result set, the key that joins it to the data
    rows, and a rule per field."""

    def __init__(self, spec: Any, settings: Settings):
        if spec is True:
            spec = {}
        if not isinstance(spec, dict):
            raise CaptureError("compare: use `compare: true` or a mapping with expected, key and fields.")
        unknown = set(spec) - {"expected", "key", "fields"}
        if unknown:
            raise CaptureError(f"compare: unknown option(s) {sorted(unknown)}. Use expected, key and fields.")
        self.settings = settings
        data_columns = list(settings.rows[0].keys()) if settings.rows and settings.rows[0] else []

        self.expected_path: Path | None = None
        if spec.get("expected"):
            self.expected_path = settings.resolve(spec["expected"])
            self.expected_rows = load_rows(self.expected_path)
        else:
            if settings.csv_path is None:
                raise CaptureError("compare: set `compare.expected` (a result set CSV) or `data.csv`.")
            self.expected_rows = settings.rows
        columns = list(self.expected_rows[0].keys())
        where_csv = self.expected_path.name if self.expected_path else "the data CSV"

        self.key = spec.get("key")
        if self.expected_path is not None:
            if not self.key:
                shared = [c for c in columns if c in data_columns]
                if not shared:
                    raise CaptureError(
                        f"compare.key: {where_csv} and the data CSV share no column. Set `key` to the "
                        "column that names each record in both files."
                    )
                self.key = shared[0]
            for name, cols in ((where_csv, columns), ("the data CSV", data_columns)):
                if self.key not in cols:
                    raise CaptureError(f"compare.key: column {self.key!r} is not in {name}.")
        elif self.key and self.key not in columns:
            raise CaptureError(f"compare.key: column {self.key!r} is not in the data CSV.")

        self.index: dict[str, dict[str, str]] | None = None
        if self.expected_path is not None:
            self.index = {}
            for number, row in enumerate(self.expected_rows, 2):
                value = row.get(self.key, "")
                if value in self.index:
                    raise CaptureError(
                        f"{where_csv} line {number}: {self.key} {value!r} appears twice. Each record "
                        "needs one expected row."
                    )
                self.index[value] = row

        extracted = extract_names(settings.raw_steps)
        fields = spec.get("fields")
        if fields is None:
            fields = {name: {} for name in extracted if name in columns}
        elif isinstance(fields, list):
            fields = {str(name): {} for name in fields}
        if not isinstance(fields, dict) or not fields:
            raise CaptureError(
                f"compare: no field to check. Name each `extract` step after a column in {where_csv}, "
                "or list them under compare.fields."
            )
        self.rules: list[FieldRule] = []
        for name, rule_spec in fields.items():
            where = f"compare.fields.{name}"
            rule = FieldRule(str(name), rule_spec, where)
            if rule.name not in extracted:
                raise CaptureError(f"{where}: there is no `extract: {rule.name}` step to read it from.")
            if rule.column not in columns:
                raise CaptureError(f"{where}: column {rule.column!r} is not in {where_csv}.")
            self.rules.append(rule)
        self.secret_fields = {
            rule.name for rule in self.rules
            if rule.column in settings.secret_columns or SECRET_NAME_RE.search(rule.column)
        }
        if self.expected_path is not None:
            for row in self.expected_rows:
                for rule in self.rules:
                    if rule.name in self.secret_fields and row.get(rule.column):
                        settings.secrets.append(row[rule.column])

    def expected_for(self, index: int) -> dict[str, str] | None:
        if self.index is None:
            return self.settings.rows[index] if index < len(self.settings.rows) else None
        if index >= len(self.settings.rows):
            return None
        return self.index.get(self.settings.rows[index].get(self.key, ""))

    def unused(self, indexes: list[int]) -> int:
        """Expected rows that no data row in this run points at."""
        if self.index is None:
            return 0
        used = {self.settings.rows[i].get(self.key, "") for i in indexes if i < len(self.settings.rows)}
        return sum(1 for value in self.index if value not in used)

    def check_row(self, index: int, captured: dict[str, str], status: str,
                  previous: list[dict] | None = None) -> tuple[str, list[dict]]:
        expected_row = self.expected_for(index)
        old = {check["field"]: check for check in previous or []}
        secrets = self.settings.secrets
        checks = []
        for rule in self.rules:
            if rule.name in self.secret_fields and previous is not None and rule.name in old:
                # Secret values are masked in the manifest, so keep the result of the live run.
                checks.append(old[rule.name])
                continue
            expected = (expected_row or {}).get(rule.column, "")
            result, want, got = rule.check(expected, captured.get(rule.name, ""))
            if expected_row is None or (status == "failed" and rule.name not in captured):
                # No expected row, or the capture stopped before it read this field.
                result = "unchecked"
            checks.append({
                "field": rule.name,
                "result": result,
                "expected": mask_text(expected, secrets),
                "captured": mask_text(captured.get(rule.name, ""), secrets),
                "expected_as": mask_text(want, secrets) if result in ("cleaned", "mismatch") else "",
                "captured_as": mask_text(got, secrets) if result in ("cleaned", "mismatch") else "",
            })
        if status == "failed":
            outcome = "failed"
        elif expected_row is None:
            outcome = "no_result"
        elif any(check["result"] in ("mismatch", "missing") for check in checks):
            outcome = "mismatch"
        else:
            outcome = "match"
        return outcome, checks

    def describe(self) -> dict[str, Any]:
        return {
            "expected": self.expected_path.name if self.expected_path else "(data CSV)",
            "key": self.key or "",
            "fields": [{"name": r.name, "label": r.label, "type": r.type, "column": r.column}
                       for r in self.rules],
        }


# --------------------------------------------------------------------------
# Browser helpers
# --------------------------------------------------------------------------

def locate(page: Any, target: Any) -> Any:
    """Turn a selector string or a locator mapping into a Playwright locator.

    A string is any Playwright selector (CSS, `text=...`, `role=...`, XPath).
    A mapping uses one of: role (+ name), label, placeholder, text, test_id,
    title, alt or css, with optional `nth` and `exact`.
    """
    if isinstance(target, str):
        loc = page.locator(target)
        return loc.first
    if not isinstance(target, dict):
        raise CaptureError(f"Cannot use {target!r} as an element. Give a selector or a mapping.")
    spec = dict(target)
    nth = spec.pop("nth", None)
    exact = spec.pop("exact", None)
    kinds = [key for key in LOCATOR_KEYS if key in spec]
    if len(kinds) != 1:
        raise CaptureError(f"Element {target!r} needs exactly one of {', '.join(LOCATOR_KEYS)}.")
    kind = kinds[0]
    value = spec.pop(kind)
    name = spec.pop("name", None)
    if spec:
        raise CaptureError(f"Element {target!r}: unknown key(s) {sorted(spec)}.")
    if kind == "role":
        loc = page.get_by_role(value, name=name, exact=exact)
    elif kind == "label":
        loc = page.get_by_label(value, exact=exact)
    elif kind == "placeholder":
        loc = page.get_by_placeholder(value, exact=exact)
    elif kind == "text":
        loc = page.get_by_text(value, exact=exact)
    elif kind == "test_id":
        loc = page.get_by_test_id(value)
    elif kind == "title":
        loc = page.get_by_title(value, exact=exact)
    elif kind == "alt":
        loc = page.get_by_alt_text(value, exact=exact)
    else:
        loc = page.locator(value)
    return loc.nth(int(nth)) if nth is not None else loc.first


def describe(target: Any) -> str:
    if isinstance(target, dict):
        return ", ".join(f"{k}={v}" for k, v in target.items())
    return str(target)


def settle(page: Any, timeout_ms: int = 5000) -> None:
    """Give the page a moment to finish loading. Never fails."""
    try:
        page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:
        pass


def is_logged_in(page: Any, rule: dict[str, Any]) -> bool:
    url_part = rule.get("url_contains")
    if url_part and url_part not in page.url:
        return False
    selector = rule.get("selector")
    if selector:
        try:
            return bool(locate(page, selector).is_visible())
        except Exception:
            return False
    return True


def visible(page: Any, selector: str) -> Any | None:
    try:
        loc = page.locator(selector).first
        return loc if loc.is_visible() else None
    except Exception:
        return None


# --------------------------------------------------------------------------
# Step runner
# --------------------------------------------------------------------------

class StepRunner:
    def __init__(self, page: Any, settings: Settings, out_dir: Path | None,
                 log: Callable[[str], None]):
        self.page = page
        self.settings = settings
        self.out_dir = out_dir
        self.log = log
        self.shot_count = 0
        self.screenshots: list[dict[str, Any]] = []
        self.extracted: dict[str, str] = {}
        # Unmasked values, kept in memory only, so secret fields can still be compared.
        self.raw_extracted: dict[str, str] = {}

    def run(self, steps: list[dict], where: str = "step") -> None:
        for index, step in enumerate(steps, 1):
            action, target, options = parse_step(step, f"{where} {index}")
            label = f"{where} {index} {action} {describe(target)}"
            try:
                self.run_one(action, target, options, f"{where} {index}")
            except CaptureError:
                raise
            except Exception as exc:
                message = mask_text(str(exc).splitlines()[0] if str(exc) else repr(exc),
                                    self.settings.secrets)
                if options.get("optional"):
                    self.log(f"    skipped (optional): {mask_text(label, self.settings.secrets)}: {message}")
                    continue
                self.failure_shot()
                raise CaptureError(f"{mask_text(label, self.settings.secrets)} failed: {message}") from None

    def run_one(self, action: str, target: Any, options: dict[str, Any], where: str) -> None:
        page = self.page
        timeout = int(float(options.get("timeout", self.settings.timeout_ms / 1000)) * 1000)
        secret = bool(options.get("secret"))
        shown = "***" if secret else mask_text(describe(options.get("value", "")), self.settings.secrets)

        if action == "goto":
            url = urljoin(self.settings.base_url, str(target).lstrip("/")) if not re.match(r"^[a-z]+://", str(target)) else str(target)
            self.log(f"    goto {url}")
            page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            settle(page)
        elif action == "click":
            self.log(f"    click {describe(target)}")
            locate(page, target).click(timeout=timeout)
            if options.get("settle", True):
                settle(page, 3000)
        elif action == "fill":
            self.log(f"    fill {describe(target)} = {shown}")
            locate(page, target).fill(str(options["value"]), timeout=timeout)
        elif action == "type":
            self.log(f"    type {describe(target)} = {shown}")
            loc = locate(page, target)
            loc.click(timeout=timeout)
            loc.press_sequentially(str(options["value"]), delay=int(options.get("delay", 40)), timeout=timeout)
        elif action == "press":
            key = str(target)
            self.log(f"    press {key}")
            if options.get("selector"):
                locate(page, options["selector"]).press(key, timeout=timeout)
            else:
                page.keyboard.press(key)
            if options.get("settle", True):
                settle(page, 3000)
        elif action == "select":
            self.log(f"    select {describe(target)} = {shown}")
            locate(page, target).select_option(str(options["value"]), timeout=timeout)
        elif action in ("check", "uncheck"):
            self.log(f"    {action} {describe(target)}")
            getattr(locate(page, target), action)(timeout=timeout)
        elif action == "hover":
            self.log(f"    hover {describe(target)}")
            locate(page, target).hover(timeout=timeout)
        elif action == "scroll":
            self.log(f"    scroll {describe(target)}")
            if target == "bottom":
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            elif target == "top":
                page.evaluate("window.scrollTo(0, 0)")
            else:
                locate(page, target).scroll_into_view_if_needed(timeout=timeout)
        elif action == "wait_for":
            self.log(f"    wait for {describe(target)}")
            locate(page, target).wait_for(state=options.get("state", "visible"), timeout=timeout)
        elif action == "wait_for_url":
            self.log(f"    wait for url containing {target}")
            part = str(target)
            page.wait_for_url(lambda url: part in url, timeout=timeout)
        elif action == "wait":
            page.wait_for_timeout(float(target) * 1000)
        elif action == "screenshot":
            self.screenshot(str(target), options, timeout)
        elif action == "extract":
            self.extract(str(target), options, timeout)
        elif action == "if_visible":
            loc = locate(page, target)
            wait_ms = int(float(options.get("timeout", 3)) * 1000)
            try:
                loc.wait_for(state="visible", timeout=wait_ms)
                shown_now = True
            except Exception:
                shown_now = False
            branch = options.get("then") if shown_now else options.get("else")
            self.log(f"    if visible {describe(target)}: {'yes' if shown_now else 'no'}")
            if branch:
                self.run(branch, f"{where}.{'then' if shown_now else 'else'}")

    def screenshot(self, name: str, options: dict[str, Any], timeout: int) -> None:
        if self.out_dir is None:
            self.log(f"    screenshot {name} (not saved during login)")
            return
        settle(self.page)
        self.shot_count += 1
        file_name = f"{self.shot_count:02d}_{slug(name, 'screen')}.png"
        path = self.out_dir / file_name
        # A string mask covers every match, not only the first.
        masks = [self.page.locator(item) if isinstance(item, str) else locate(self.page, item)
                 for item in (options.get("mask") or [])]
        if options.get("selector"):
            locate(self.page, options["selector"]).screenshot(
                path=str(path), mask=masks, mask_color="#000000", timeout=timeout)
        else:
            self.page.screenshot(path=str(path), full_page=bool(options.get("full_page", True)),
                                 mask=masks, mask_color="#000000", timeout=timeout)
        self.screenshots.append({
            "name": name,
            "file": file_name,
            "url": self.page.url,
            "title": self.page.title(),
        })
        self.log(f"    saved {file_name}")

    def extract(self, name: str, options: dict[str, Any], timeout: int) -> None:
        loc = locate(self.page, options["selector"])
        if options.get("all"):
            raw = options["selector"]
            many = self.page.locator(raw) if isinstance(raw, str) else loc
            texts = [t.strip() for t in many.all_inner_texts() if t.strip()]
            value = " | ".join(texts)
        elif options.get("attribute"):
            value = loc.get_attribute(str(options["attribute"]), timeout=timeout) or ""
        else:
            value = loc.inner_text(timeout=timeout)
        self.raw_extracted[name] = " ".join(value.split())
        value = mask_text(self.raw_extracted[name], self.settings.secrets)
        self.extracted[name] = value
        self.log(f"    extract {name} = {value[:80]}")

    def failure_shot(self) -> None:
        if self.out_dir is None:
            return
        try:
            path = self.out_dir / f"{self.shot_count + 1:02d}_FAIL.png"
            self.page.screenshot(path=str(path), full_page=True)
            self.screenshots.append({"name": "FAIL", "file": path.name, "url": self.page.url,
                                     "title": self.page.title()})
        except Exception:
            pass


# --------------------------------------------------------------------------
# Login
# --------------------------------------------------------------------------

def launch_browser(pw: Any, settings: Settings, headless: bool) -> Any:
    kind = settings.config.get("browser", "chromium")
    if kind not in ("chromium", "firefox", "webkit"):
        raise CaptureError("browser must be chromium, firefox or webkit. Use `channel` for Chrome or Edge.")
    kwargs: dict[str, Any] = {"headless": headless}
    if settings.config.get("channel"):
        kwargs["channel"] = settings.config["channel"]
    if settings.config.get("slow_mo"):
        kwargs["slow_mo"] = int(settings.config["slow_mo"])
    return getattr(pw, kind).launch(**kwargs)


def new_context(browser: Any, settings: Settings, use_session: bool) -> Any:
    viewport = settings.config.get("viewport") or {"width": 1440, "height": 900}
    kwargs: dict[str, Any] = {"viewport": viewport}
    if use_session and settings.session_file.is_file():
        kwargs["storage_state"] = str(settings.session_file)
    context = browser.new_context(**kwargs)
    context.set_default_timeout(settings.timeout_ms)
    return context


def wait_until_logged_in(page: Any, rule: dict[str, Any], seconds: float,
                         stop_when: Callable[[], bool] | None = None) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if is_logged_in(page, rule):
            return True
        if stop_when and stop_when():
            return False
        page.wait_for_timeout(1000)
    return is_logged_in(page, rule)


def try_sso(page: Any, settings: Settings, log: Callable[[str], None]) -> bool:
    """Type the SSO email into each login screen it meets until signed in.

    Returns False as soon as a password field shows up, because that means the
    identity provider wants something only the person can give.
    """
    login = settings.login
    rule = login["logged_in_when"]
    seconds = float(login.get("sso_timeout", 45))

    if login.get("sso_steps"):
        variables = {**settings.env}
        steps = substitute(login["sso_steps"], variables, "login.sso_steps")
        StepRunner(page, settings, None, log).run(steps, "sso step")
        return wait_until_logged_in(
            page, rule, seconds, lambda: visible(page, login.get("password_field", DEFAULT_PASSWORD_FIELDS)) is not None
        )

    email = login.get("email") or settings.env.get("SSO_EMAIL")
    if not email:
        log("  No SSO email set (SSO_EMAIL in .env or login.email). Skipping SSO.")
        return False
    if login.get("sso_button"):
        button = visible(page, login["sso_button"]) if isinstance(login["sso_button"], str) else None
        try:
            (button or locate(page, login["sso_button"])).click(timeout=5000)
            settle(page, 3000)
        except Exception:
            log("  SSO button not found, carrying on.")

    email_fields = login.get("email_field", DEFAULT_EMAIL_FIELDS)
    password_fields = login.get("password_field", DEFAULT_PASSWORD_FIELDS)
    confirm = login.get("confirm_buttons") or []
    filled_on: set[str] = set()
    deadline = time.time() + seconds
    while time.time() < deadline:
        if is_logged_in(page, rule):
            return True
        if visible(page, password_fields):
            log("  The sign-in page asks for a password. SSO cannot finish on its own.")
            return False
        field = visible(page, email_fields)
        page_key = page.url.split("?")[0]
        if field is not None and page_key not in filled_on:
            current = (field.input_value() or "").strip()
            if current.lower() != email.lower():
                field.fill(email)
            log(f"  Entered the SSO email on {page_key}")
            field.press("Enter")
            filled_on.add(page_key)
            settle(page, 3000)
            continue
        for selector in confirm:
            button = visible(page, selector)
            if button is not None:
                log(f"  Clicked {selector}")
                button.click()
                settle(page, 3000)
                break
        page.wait_for_timeout(1000)
    return is_logged_in(page, rule)


def login_and_save(pw: Any, settings: Settings, log: Callable[[str], None]) -> None:
    login = settings.login
    mode = settings.mode
    rule = login["logged_in_when"]
    # Manual sign-in needs a window the person can see, even for headless runs.
    headless = settings.headless and mode == "sso"
    browser = launch_browser(pw, settings, headless)
    try:
        context = new_context(browser, settings, use_session=False)
        page = context.new_page()
        url = login.get("url") or settings.base_url
        url = url if re.match(r"^[a-z]+://", url) else urljoin(settings.base_url, url.lstrip("/"))
        log(f"Signing in at {url}")
        page.goto(url, wait_until="domcontentloaded")
        settle(page)

        done = wait_until_logged_in(page, rule, 3)
        if not done and mode in ("auto", "sso"):
            log("  Trying SSO.")
            done = try_sso(page, settings, log)
            if not done and mode == "sso":
                raise CaptureError(
                    "SSO did not finish. Run again with --login manual (or login.mode: auto) "
                    "to sign in by hand."
                )
        if not done:
            seconds = float(login.get("manual_timeout", 300))
            log("")
            log(f"  >>> Sign in to the portal in the browser window. Waiting up to {int(seconds)} s.")
            log("  >>> The capture starts by itself once the signed-in page shows.")
            done = wait_until_logged_in(page, rule, seconds)
            if not done:
                raise CaptureError("Timed out waiting for sign-in. Nothing was captured.")
        log("  Signed in.")
        settings.session_file.parent.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=str(settings.session_file))
        settings.landing_file.write_text(json.dumps({"landing_url": page.url}), encoding="utf-8")
        for path in (settings.session_file, settings.landing_file):
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        log(f"  Session saved to {settings.session_file} (reused for {settings.session_max_age_h:g} h).")
    finally:
        browser.close()


def session_works(context: Any, settings: Settings) -> bool:
    page = context.new_page()
    try:
        url = settings.login.get("check_url") or settings.landing_url() or settings.base_url
        url = url if re.match(r"^[a-z]+://", url) else urljoin(settings.base_url, url.lstrip("/"))
        page.goto(url, wait_until="domcontentloaded")
        settle(page)
        return wait_until_logged_in(page, settings.login["logged_in_when"], 8)
    except Exception:
        return False
    finally:
        page.close()


# --------------------------------------------------------------------------
# Run
# --------------------------------------------------------------------------

def comparison_summary(manifest: dict[str, Any]) -> dict[str, dict[str, int]]:
    results = {key: 0 for key in RESULTS}
    outcomes = {key: 0 for key in ("match", "mismatch", "failed", "no_result")}
    for row in manifest["rows"]:
        outcomes[row.get("outcome", "match")] = outcomes.get(row.get("outcome", "match"), 0) + 1
        for check in row.get("checks", []):
            results[check["result"]] += 1
    return {"results": results, "outcomes": outcomes}


def exit_code(manifest: dict[str, Any]) -> int:
    if manifest.get("failed"):
        return 1
    if manifest.get("comparison"):
        outcomes = comparison_summary(manifest)["outcomes"]
        if outcomes["mismatch"] or outcomes["no_result"]:
            return 1
    return 0


def render_report(manifest: dict[str, Any]) -> str:
    """The run's index.html: one self-contained page with the data inline."""
    comparison = manifest.get("comparison")
    if comparison:
        fields = comparison["fields"]
    else:
        names = list(dict.fromkeys(key for row in manifest["rows"] for key in row["extracted"]))
        fields = [{"name": n, "label": n.replace("_", " ").capitalize(), "type": "text"} for n in names]
    rows = []
    for row in manifest["rows"]:
        if comparison:
            cells = [[c["result"], c["expected"], c["captured"], c["expected_as"], c["captured_as"]]
                     for c in row.get("checks", [])]
        else:
            cells = [[None, "", row["extracted"].get(f["name"], ""), "", ""] for f in fields]
        rows.append({
            "n": row["row"],
            "label": row["label"],
            "status": row["status"],
            "outcome": row.get("outcome") or row["status"],
            "error": row.get("error", ""),
            "shots": [{"name": s["name"], "file": f"{row['label']}/{s['file']}", "url": s.get("url", ""),
                       "title": s.get("title", "")} for s in row["screenshots"]],
            "cells": cells,
        })
    data = {
        "version": __version__,
        "run_id": manifest["run_id"],
        "base_url": manifest["base_url"],
        "started": manifest.get("started", ""),
        "finished": manifest.get("finished", ""),
        "compare": bool(comparison),
        "expected": (comparison or {}).get("expected", ""),
        "key": (comparison or {}).get("key", ""),
        "unused": (comparison or {}).get("unused", 0),
        "fields": fields,
        "rows": rows,
    }
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    try:
        template = REPORT_TEMPLATE.read_text(encoding="utf-8")
    except OSError:
        return ("<!doctype html><meta charset=utf-8><title>Web capture report</title>"
                "<p>report_template.html is missing next to web_capture.py, so this report could "
                "not be drawn. The data is in manifest.json and extracted.csv.</p>")
    title = f"Web capture {manifest['run_id']}"
    return template.replace("__TITLE__", title).replace("__REPORT_DATA__", payload)


def write_outputs(run_dir: Path, manifest: dict[str, Any]) -> None:
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    fields = sorted({key for row in manifest["rows"] for key in row["extracted"]})
    if fields:
        with (run_dir / "extracted.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["row", "label", "status", *fields])
            for row in manifest["rows"]:
                writer.writerow([row["row"], row["label"], row["status"],
                                 *[row["extracted"].get(f, "") for f in fields]])

    if manifest.get("comparison"):
        with (run_dir / "comparison.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["row", "label", "outcome", "field", "result", "expected", "captured"])
            for row in manifest["rows"]:
                for check in row.get("checks", []):
                    writer.writerow([row["row"], row["label"], row.get("outcome", ""), check["field"],
                                     check["result"], check["expected"], check["captured"]])

    (run_dir / "index.html").write_text(render_report(manifest), encoding="utf-8")


def print_comparison(manifest: dict[str, Any], log: Callable[[str], None]) -> None:
    comparison = manifest.get("comparison")
    if not comparison:
        return
    summary = comparison_summary(manifest)
    results, outcomes = summary["results"], summary["outcomes"]
    checked = results["match"] + results["cleaned"] + results["mismatch"] + results["missing"]
    log(f"Compared {len(comparison['fields'])} fields with {comparison['expected']}: "
        f"{outcomes['match']} of {len(manifest['rows'])} records match.")
    log(f"  {checked} values checked: {results['match']} same, {results['cleaned']} same after "
        f"cleanup, {results['mismatch']} different, {results['missing']} not captured.")
    if outcomes["no_result"]:
        n = outcomes['no_result']
        log(f"  {n} record{' has' if n == 1 else 's have'} no row in {comparison['expected']}.")
    if comparison.get("unused"):
        log(f"  {comparison['unused']} rows in {comparison['expected']} are not in this run.")


def find_run_dir(settings: Settings, target: str) -> Path:
    if target and target != "latest":
        path = Path(target).expanduser()
        for candidate in (path, settings.output_root / target):
            if (candidate / "manifest.json").is_file():
                return candidate.resolve()
        raise CaptureError(f"No run at {target}. Give a folder under {settings.output_root} or its run id.")
    runs = sorted(p for p in settings.output_root.glob("*/manifest.json")) if settings.output_root.is_dir() else []
    if not runs:
        raise CaptureError(f"No runs in {settings.output_root} yet.")
    return runs[-1].parent


def rebuild_report(settings: Settings, target: str) -> int:
    run_dir = find_run_dir(settings, target)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    if settings.compare:
        for row in manifest["rows"]:
            row["outcome"], row["checks"] = settings.compare.check_row(
                int(row["row"]) - 1, row.get("extracted", {}), row["status"], row.get("checks"))
        manifest["comparison"] = {
            **settings.compare.describe(),
            "unused": settings.compare.unused([int(r["row"]) - 1 for r in manifest["rows"]]),
        }
    write_outputs(run_dir, manifest)
    print_comparison(manifest, print)
    print(f"Open {run_dir / 'index.html'}")
    return exit_code(manifest)


def check_only(settings: Settings) -> int:
    run_id = "check"
    print(f"Config: {settings.config_path}")
    print(f"Portal: {settings.base_url}")
    print(f"Login: {settings.mode}" + (
        f" (session {'fresh' if settings.session_is_fresh() else 'missing or expired'})"
        if settings.mode != "none" else ""))
    if settings.mode in ("auto", "sso") and not settings.login.get("sso_steps"):
        has_email = bool(settings.login.get("email") or settings.env.get("SSO_EMAIL"))
        print(f"SSO email: {'set' if has_email else 'NOT SET (add SSO_EMAIL to .env)'}")
    compare = settings.compare
    if compare:
        source = compare.describe()["expected"]
        joined = f" joined on {compare.key}" if compare.index is not None else ""
        print(f"Compare: {len(compare.rules)} fields with {source}{joined}")
        for rule in compare.rules:
            extra = "" if rule.column == rule.name else f" (column {rule.column})"
            print(f"  {rule.name}{extra}: {rule.type}{', any case' if rule.ignore_case else ''}")
    no_expected = 0
    for index in settings.selected:
        label, steps = settings.row_steps(index, run_id)
        validate_steps(steps)
        note = ""
        if compare and compare.expected_for(index) is None:
            no_expected += 1
            note = f", no row in {compare.describe()['expected']}"
        print(f"  row {index + 1}: {label} ({len(steps)} steps{note}) ok")
    if no_expected:
        print(f"{no_expected} row{' has' if no_expected == 1 else 's have'} no expected values. "
              "They are captured but not checked.")
    print("All rows resolve.")
    return 0


def run(settings: Settings) -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise CaptureError(
            "Playwright is not installed. Run:\n"
            "  pip install -r tools/web-capture/requirements.txt\n"
            "  python -m playwright install chromium"
        ) from None

    # Resolve every row before opening a browser, so a missing column fails fast.
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    planned = [(index, *settings.row_steps(index, run_id)) for index in settings.selected]

    run_dir = settings.output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    log_file = (run_dir / "capture.log").open("w", encoding="utf-8")

    def log(message: str) -> None:
        message = mask_text(message, settings.secrets)
        print(message, flush=True)
        log_file.write(message + "\n")

    manifest: dict[str, Any] = {
        "run_id": run_id,
        "config": str(settings.config_path),
        "base_url": settings.base_url,
        "started": datetime.now().isoformat(timespec="seconds"),
        "rows": [],
    }

    try:
        with sync_playwright() as pw:
            logged_in_now = False
            if settings.mode != "none" and not settings.session_is_fresh():
                login_and_save(pw, settings, log)
                logged_in_now = True

            browser = launch_browser(pw, settings, settings.headless)
            context = new_context(browser, settings, use_session=settings.mode != "none")
            if settings.mode != "none" and not session_works(context, settings):
                if logged_in_now:
                    raise CaptureError(
                        "Signed in, but the saved session does not open the portal. The portal "
                        "may keep its login in sessionStorage. Check login.logged_in_when and check_url."
                    )
                log("Saved session has expired. Signing in again.")
                context.close()
                browser.close()
                login_and_save(pw, settings, log)
                browser = launch_browser(pw, settings, settings.headless)
                context = new_context(browser, settings, use_session=True)
                if not session_works(context, settings):
                    raise CaptureError("Still not signed in after a fresh login.")

            stop_on_error = bool(settings.config.get("stop_on_error", False))
            for index, label, steps in planned:
                row_dir = run_dir / label
                if row_dir.exists():
                    label = f"{label}-{index + 1}"
                    row_dir = run_dir / label
                row_dir.mkdir(parents=True)
                log(f"Row {index + 1}: {label}")
                page = context.new_page()
                runner = StepRunner(page, settings, row_dir, log)
                status, error = "passed", ""
                try:
                    runner.run(steps)
                except CaptureError as exc:
                    status, error = "failed", mask_text(str(exc), settings.secrets)
                    log(f"  FAILED: {error}")
                finally:
                    page.close()
                entry: dict[str, Any] = {
                    "row": index + 1,
                    "label": label,
                    "status": status,
                    "error": error,
                    "screenshots": runner.screenshots,
                    "extracted": runner.extracted,
                }
                if settings.compare:
                    entry["outcome"], entry["checks"] = settings.compare.check_row(
                        index, runner.raw_extracted, status)
                    differ = [c["field"] for c in entry["checks"] if c["result"] in ("mismatch", "missing")]
                    if status == "passed" and differ:
                        log(f"  differs from the result set: {', '.join(differ)}")
                manifest["rows"].append(entry)
                if status == "failed" and stop_on_error:
                    log("Stopping because stop_on_error is on.")
                    break

            # Keep the session fresh for the next run.
            if settings.mode != "none":
                context.storage_state(path=str(settings.session_file))
            context.close()
            browser.close()
    finally:
        manifest["finished"] = datetime.now().isoformat(timespec="seconds")
        manifest["passed"] = sum(1 for r in manifest["rows"] if r["status"] == "passed")
        manifest["failed"] = sum(1 for r in manifest["rows"] if r["status"] == "failed")
        if settings.compare:
            manifest["comparison"] = {**settings.compare.describe(),
                                      "unused": settings.compare.unused(settings.selected)}
        write_outputs(run_dir, manifest)
        log(f"Done. {manifest['passed']} captured, {manifest['failed']} failed.")
        print_comparison(manifest, log)
        log(f"Open {run_dir / 'index.html'}")
        log_file.close()
    return exit_code(manifest)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="web_capture",
        description="QAlprit Web Capture: click through a web portal, save screenshots and check values.",
    )
    parser.add_argument("--config", "-c", default="capture.yaml", help="Steps file (default: capture.yaml)")
    parser.add_argument("--env", help="Path to the .env file (default: .env next to the config)")
    parser.add_argument("--csv", help="CSV with one row per pass. Overrides data.csv in the config.")
    parser.add_argument("--rows", help="Only these CSV rows, numbered from 1, for example 1-3,7")
    parser.add_argument("--login", choices=LOGIN_MODES, help="Override login.mode")
    parser.add_argument("--fresh-login", action="store_true", help="Ignore the saved session and sign in again")
    parser.add_argument("--headless", action="store_true", help="Hide the browser (manual sign-in still opens a window)")
    parser.add_argument("--check", action="store_true", help="Check the config and CSV without opening a browser")
    parser.add_argument("--report", nargs="?", const="latest", metavar="RUN",
                        help="Rebuild the report and comparison for a past run (default: the latest)")
    parser.add_argument("--version", action="version", version=f"QAlprit Web Capture {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = Settings(Path(args.config), args)
        if args.check:
            return check_only(settings)
        if args.report:
            return rebuild_report(settings, args.report)
        if args.fresh_login and settings.session_file.is_file():
            settings.session_file.unlink()
        return run(settings)
    except CaptureError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Stopped.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
