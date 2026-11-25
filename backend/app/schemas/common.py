from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, PlainSerializer

from app.services.parsing import parse_money

# Money in: accepts numbers or SA-formatted strings. Money out: always a "1234.50" string, so
# JavaScript never rounds it as a float.
Money = Annotated[
    Decimal,
    BeforeValidator(lambda v: parse_money(v) if isinstance(v, str | int | float) else v),
    Field(max_digits=14, decimal_places=2),
    PlainSerializer(lambda d: f"{d:.2f}", return_type=str, when_used="json"),
]
NonNegativeMoney = Annotated[Money, Field(ge=0)]


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class ImportRowError(BaseModel):
    row: int  # 1-based spreadsheet row, header is row 1
    field: str | None
    message: str


class ImportResult(BaseModel):
    dry_run: bool
    total_rows: int
    valid: int
    created: int
    duplicates: int
    errors: list[ImportRowError]
    unmapped_columns: list[str]
    preview: list[dict[str, object]]
