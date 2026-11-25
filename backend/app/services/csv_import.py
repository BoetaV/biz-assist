"""Read CSV exports from Excel, Google Sheets, Sage, Xero etc. into field-keyed rows."""

import csv
import io
import re
from dataclasses import dataclass

from pydantic import ValidationError

from app.schemas.common import ImportRowError

MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 5000


class CsvImportError(ValueError):
    """The file as a whole can't be imported (as opposed to a bad row)."""


@dataclass
class ParsedCsv:
    rows: list[tuple[int, dict[str, str]]]  # (spreadsheet row number, {field: raw value})
    unmapped_columns: list[str]


def _norm_header(h: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", h.lower()).split())


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):  # Excel on Windows saves "CSV" as cp1252
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CsvImportError("Couldn't read the file. Save it as CSV (UTF-8) and try again.")


def parse_csv(data: bytes, aliases: dict[str, set[str]], required: set[str]) -> ParsedCsv:
    """Map columns to fields via `aliases` ({field: {accepted header names}})."""
    if len(data) > MAX_IMPORT_BYTES:
        raise CsvImportError("File is larger than 2 MB. Split it into smaller files.")
    text = _decode(data)
    if not text.strip():
        raise CsvImportError("The file is empty.")

    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(
            text[:8192], delimiters=",;\t"
        )
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)

    try:
        header = next(reader)
    except StopIteration:
        raise CsvImportError("The file is empty.") from None

    lookup = {alias: field for field, names in aliases.items() for alias in names}
    column_field: dict[int, str] = {}
    unmapped: list[str] = []
    for i, h in enumerate(header):
        field = lookup.get(_norm_header(h))
        if field and field not in column_field.values():
            column_field[i] = field
        elif h.strip():
            unmapped.append(h.strip())

    missing = required - set(column_field.values())
    if missing:
        expected = ", ".join(sorted(missing))
        raise CsvImportError(
            f"Couldn't find a column for: {expected}. Check the header row "
            "or download the template."
        )

    rows: list[tuple[int, dict[str, str]]] = []
    for line_no, values in enumerate(reader, start=2):
        if not any(v.strip() for v in values):
            continue  # blank line
        if len(rows) >= MAX_IMPORT_ROWS:
            raise CsvImportError(f"Too many rows: the limit is {MAX_IMPORT_ROWS} per file.")
        row = {
            field: values[i].strip() if i < len(values) else "" for i, field in column_field.items()
        }
        rows.append((line_no, row))
    return ParsedCsv(rows=rows, unmapped_columns=unmapped)


# Pydantic's messages are written for developers; owners see these instead.
_FRIENDLY = {
    "missing": "Required",
    "string_too_short": "Required",
    "string_too_long": "Too long",
    "value_error": None,  # our own validators already speak plain language
    "decimal_parsing": "Not an amount",
    "greater_than_equal": "Can't be negative",
    "decimal_max_digits": "Amount is too large",
}


def validation_errors(row: int, exc: ValidationError) -> list[ImportRowError]:
    out = []
    for err in exc.errors():
        field = str(err["loc"][0]) if err["loc"] else None
        friendly = _FRIENDLY.get(str(err["type"]))
        if str(err["type"]).startswith("value_error") and "email" in str(err["msg"]).lower():
            friendly = "Not a valid email address"
        msg = friendly or str(err["msg"]).removeprefix("Value error, ")
        out.append(ImportRowError(row=row, field=field, message=msg))
    return out


def aliases(*names: str) -> set[str]:
    return {_norm_header(n) for n in names}
