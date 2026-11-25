"""Read bank statements (milestone 11): CSV exports from internet banking, and OFX.

SA banks' CSV layouts differ and change, so instead of one parser per bank we look for a header
row (anywhere in the first lines: some banks put account details above it) and recognise the
columns by name: a date, one or more description columns, and either one signed amount column
or separate credit / debit columns. Pure functions only; tested in tests/test_bank.py.
"""

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from app.services.parsing import parse_money

MAX_BYTES = 2 * 1024 * 1024
HEADER_SCAN_ROWS = 30


class StatementError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class StatementLine:
    posted_on: date
    description: str
    amount: Decimal  # positive = money in
    bank_id: str | None = None  # OFX FITID, when the bank gives one


@dataclass
class ParsedStatement:
    format: str  # "csv" | "ofx"
    lines: list[StatementLine] = field(default_factory=list)
    skipped_rows: int = 0  # rows we couldn't read (totals, blank lines, opening balance...)


# --- values ---------------------------------------------------------------------------

_DATE_FORMATS = (
    "%Y/%m/%d",
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%Y%m%d",
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%d %b %y",
    "%d/%m/%y",
)


def parse_date(raw: str) -> date:
    s = raw.strip()
    s = re.sub(r"[T ]\d{1,2}:\d{2}(:\d{2})?.*$", "", s) if re.match(r"\d{4}", s) else s
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{raw}' is not a date")


def parse_amount(raw: str) -> Decimal:
    """Bank amounts: "1 234.56", "-1234,56", "(500.00)", "500.00 Cr", "500.00 Dr"."""
    s = raw.strip()
    sign = 1
    if m := re.fullmatch(r"(.*?)\s*(CR|DR|C|D)\.?", s, flags=re.IGNORECASE):
        s, marker = m.group(1), m.group(2).upper()
        sign = -1 if marker.startswith("D") else 1
    if s.startswith("(") and s.endswith(")"):
        s, sign = s[1:-1], -sign
    if s.endswith("-"):  # "500.00-"
        s, sign = s[:-1], -sign
    return parse_money(s) * sign


# --- CSV ------------------------------------------------------------------------------


def _norm(h: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", h.lower()).split())


DATE_HEADERS = {
    "date",
    "transaction date",
    "posting date",
    "posted date",
    "value date",
    "trans date",
}
AMOUNT_HEADERS = {"amount", "transaction amount", "amount zar", "amount r", "value"}
CREDIT_HEADERS = {"credit", "credits", "credit amount", "money in", "deposit", "deposits", "in"}
DEBIT_HEADERS = {"debit", "debits", "debit amount", "money out", "withdrawal", "withdrawals", "out"}
DESCRIPTION_HEADERS = {
    "description",
    "details",
    "narrative",
    "transaction description",
    "transaction details",
    "reference",
    "references",
    "beneficiary",
    "payment reference",
    "description 1",
    "description 2",
    "description 3",
}


@dataclass
class _Columns:
    date: int
    descriptions: list[int]
    amount: int | None
    credit: int | None
    debit: int | None


def _find_columns(row: list[str]) -> _Columns | None:
    names = [_norm(c) for c in row]
    date_i = next((i for i, n in enumerate(names) if n in DATE_HEADERS), None)
    descs = [i for i, n in enumerate(names) if n in DESCRIPTION_HEADERS]
    amount = next((i for i, n in enumerate(names) if n in AMOUNT_HEADERS), None)
    credit = next((i for i, n in enumerate(names) if n in CREDIT_HEADERS), None)
    debit = next((i for i, n in enumerate(names) if n in DEBIT_HEADERS), None)
    if date_i is None or not descs or (amount is None and credit is None):
        return None
    return _Columns(date_i, descs, amount, credit, debit)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise StatementError("Couldn't read the file. Download it from your bank again as CSV.")


def _cell(row: list[str], i: int | None) -> str:
    return row[i].strip() if i is not None and i < len(row) else ""


def parse_csv(text: str) -> ParsedStatement:
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(
            text[:4096], delimiters=",;\t"
        )
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    cols: _Columns | None = None
    start = 0
    for i, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        if (cols := _find_columns(row)) is not None:
            start = i + 1
            break
    if cols is None:
        raise StatementError(
            "Couldn't find the Date, Description and Amount columns. Download the statement "
            "from internet banking as CSV with column headings, or as OFX."
        )
    out = ParsedStatement(format="csv")
    for row in rows[start:]:
        if not any(c.strip() for c in row):
            continue
        try:
            posted = parse_date(_cell(row, cols.date))
            if cols.amount is not None and _cell(row, cols.amount):
                amount = parse_amount(_cell(row, cols.amount))
            else:
                credit = _cell(row, cols.credit)
                debit = _cell(row, cols.debit)
                amount = abs(parse_amount(credit)) if credit else -abs(parse_amount(debit or "0"))
        except ValueError:
            out.skipped_rows += 1
            continue
        description = " ".join(d for d in (_cell(row, i) for i in cols.descriptions) if d)
        out.lines.append(StatementLine(posted, description[:500], amount))
    return out


# --- OFX ------------------------------------------------------------------------------

_TRN = re.compile(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|</BANKTRANLIST>)", re.S | re.I)


def _ofx_field(block: str, tag: str) -> str:
    m = re.search(rf"<{tag}>([^<\r\n]*)", block, flags=re.I)
    return m.group(1).strip() if m else ""


def parse_ofx(text: str) -> ParsedStatement:
    out = ParsedStatement(format="ofx")
    for block in _TRN.findall(text):
        try:
            posted = datetime.strptime(_ofx_field(block, "DTPOSTED")[:8], "%Y%m%d").date()
            amount = parse_amount(_ofx_field(block, "TRNAMT"))
        except ValueError:
            out.skipped_rows += 1
            continue
        parts = [_ofx_field(block, "NAME"), _ofx_field(block, "MEMO")]
        description = " ".join(dict.fromkeys(p for p in parts if p))  # NAME and MEMO often repeat
        out.lines.append(
            StatementLine(posted, description[:500], amount, _ofx_field(block, "FITID") or None)
        )
    if not out.lines and not out.skipped_rows:
        raise StatementError("This OFX file has no transactions in it.")
    return out


def parse_statement(data: bytes) -> ParsedStatement:
    if len(data) > MAX_BYTES:
        raise StatementError("That file is too big. Statements up to 2 MB can be imported.")
    text = _decode(data)
    head = text[:2048].upper()
    if "OFXHEADER" in head or "<OFX>" in head:
        return parse_ofx(text)
    return parse_csv(text)


def fingerprints(lines: list[StatementLine]) -> list[str]:
    """A stable id per line, so importing an overlapping statement again adds nothing twice.

    The bank's own id (OFX) when there is one; otherwise date + amount + description, plus how
    many identical lines came before it in the file (two R500 cash deposits on one day)."""
    seen: Counter[tuple[date, Decimal, str]] = Counter()
    out = []
    for line in lines:
        if line.bank_id:
            key = f"ofx|{line.bank_id}"
        else:
            base = (line.posted_on, line.amount, " ".join(line.description.upper().split()))
            seen[base] += 1
            key = f"{base[0].isoformat()}|{base[1]}|{base[2]}|{seen[base]}"
        out.append(hashlib.sha256(key.encode()).hexdigest())
    return out
