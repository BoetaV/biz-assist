"""Lenient parsing for values people type or paste from spreadsheets. Pure functions."""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Spaces of all kinds (incl. the no-break spaces Excel and Intl insert) and separators.
_NBSP, _NNBSP = chr(0xA0), chr(0x202F)
_PHONE_JUNK = re.compile(r"[\s\-().]")
_CENT = Decimal("0.01")


def normalize_phone(raw: str) -> str:
    """Return an E.164 number. SA local formats are assumed when there's no country code.

    "082 123 4567" -> "+27821234567", "0027 82 123 4567" -> "+27821234567",
    "+254 712 345678" -> "+254712345678". Raises ValueError if it can't be a phone number.
    """
    s = _PHONE_JUNK.sub("", raw)
    if s.startswith("00"):
        s = "+" + s[2:]
    if s.startswith("+"):
        digits = s[1:]
        if not digits.isdigit():
            raise ValueError("Phone number can only contain digits")
        if digits.startswith("27") and len(digits) != 11:
            raise ValueError("SA numbers have 9 digits after +27")
        if not 8 <= len(digits) <= 15:
            raise ValueError("That doesn't look like a phone number")
        return "+" + digits
    if not s.isdigit():
        raise ValueError("Phone number can only contain digits")
    if len(s) == 10 and s.startswith("0"):
        return "+27" + s[1:]
    if len(s) == 11 and s.startswith("27"):
        return "+" + s
    raise ValueError("Use a 10-digit SA number (082 123 4567) or include the country code")


def parse_money(raw: str | int | float | Decimal) -> Decimal:
    """Parse an amount as typed in SA spreadsheets into a 2-decimal Decimal.

    Accepts "R 1 234,56", "1,234.56", "1234.56", "1 234,5", "R1234". Raises ValueError.
    """
    if isinstance(raw, Decimal | int):
        value = Decimal(raw)
    elif isinstance(raw, float):
        value = Decimal(str(raw))
    else:
        s = raw.strip().replace(_NBSP, "").replace(_NNBSP, "").replace(" ", "")
        s = re.sub(r"^(ZAR|R)", "", s, flags=re.IGNORECASE)
        if not s or not re.fullmatch(r"-?[\d.,]+", s):
            raise ValueError(f"'{raw}' is not an amount")
        if "," in s and "." in s:
            # Whichever separator comes last is the decimal point.
            if s.rfind(",") > s.rfind("."):
                s = s.replace(".", "").replace(",", ".")
            else:
                s = s.replace(",", "")
        elif "," in s:
            head, _, tail = s.rpartition(",")
            # One comma followed by 1-2 digits is a decimal comma; otherwise thousands.
            s = f"{head}.{tail}" if s.count(",") == 1 and len(tail) <= 2 else s.replace(",", "")
        elif s.count(".") > 1:
            s = s.replace(".", "")
        try:
            value = Decimal(s)
        except InvalidOperation as exc:
            raise ValueError(f"'{raw}' is not an amount") from exc
    if not value.is_finite():
        raise ValueError("Amount must be a number")
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


_TRUE = {"yes", "y", "true", "t", "1", "x", "vat", "taxable"}
_FALSE = {"no", "n", "false", "f", "0", "exempt", "zero", "non-vat", "nonvat"}


def parse_bool(raw: str, *, default: bool) -> bool:
    s = raw.strip().lower()
    if not s:
        return default
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    raise ValueError(f"'{raw}' should be yes or no")


def split_tags(raw: str) -> list[str]:
    return [t for t in (p.strip() for p in re.split(r"[;|,]", raw)) if t]
