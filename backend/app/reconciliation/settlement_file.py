"""Reading a rail's settlement file: one line for each payment it paid out on a day.

1LINK and Raast give their layouts only to their members. This one is our own, with the
fields that any such file must have. A real layout needs another reader here and nothing else.
"""

import csv
import io
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from pydantic import TypeAdapter, ValidationError

from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import Rail
from app.domain.types import Amount, EndToEndId, InstitutionCode, Rrn, UtcDatetime

MAX_LINES = 50_000

REFERENCE_COLUMN = {Rail.ONELINK_IBFT: "rrn", Rail.RAAST: "end_to_end_id"}
_OTHER_COLUMNS = ("sent_at", "to_bank", "amount")

# Excel turns a 12-digit number into 6.3E+11 and loses its end. With letters it stays text.
_RRN_PREFIX = "RRN"

_REFERENCE: dict[Rail, TypeAdapter[str]] = {
    Rail.ONELINK_IBFT: TypeAdapter(Rrn),
    Rail.RAAST: TypeAdapter(EndToEndId),
}
_SENT_AT: TypeAdapter[datetime] = TypeAdapter(UtcDatetime)
_BANK: TypeAdapter[str] = TypeAdapter(InstitutionCode)
_AMOUNT: TypeAdapter[Decimal] = TypeAdapter(Amount)


class UnreadableFileError(ValueError):
    """The file cannot be used. The message is safe to show to the user."""


@dataclass(frozen=True, slots=True)
class FileLine:
    reference: str
    sent_at: datetime
    bank: str
    amount: Decimal


@dataclass(frozen=True, slots=True)
class SettlementFile:
    rail: Rail
    day: date
    lines: list[FileLine]


def read_file(content: str) -> SettlementFile:
    """Read a whole file, or refuse it: a line that is left out would look like lost money."""
    text = content.removeprefix("﻿").lstrip()
    # Excel separates with semicolons where the comma is the decimal sign.
    delimiter = ";" if ";" in text.partition("\n")[0] else ","
    rows = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    lines: list[FileLine] = []
    try:
        columns = [name.strip().lower() for name in next(rows, [])]
        rail = _find_rail(columns)
        for row in rows:
            if not any(cell.strip() for cell in row):
                continue
            if len(lines) == MAX_LINES:
                raise UnreadableFileError(f"the file has more than {MAX_LINES:,} payments")
            cells = dict(zip(columns, row, strict=False))
            lines.append(_read_line(rail, cells, rows.line_num))
    except csv.Error as error:
        raise UnreadableFileError("this is not a CSV file") from error
    if not lines:
        raise UnreadableFileError("the file has no payments in it")
    days = Counter(line.sent_at.astimezone(PAKISTAN_TIME).date() for line in lines)
    return SettlementFile(rail, days.most_common(1)[0][0], lines)


def write_file(rail: Rail, lines: Iterable[FileLine]) -> str:
    prefix = _RRN_PREFIX if rail is Rail.ONELINK_IBFT else ""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow([REFERENCE_COLUMN[rail], *_OTHER_COLUMNS])
    for line in lines:
        sent_at = line.sent_at.astimezone(PAKISTAN_TIME).isoformat(timespec="seconds")
        writer.writerow([prefix + line.reference, sent_at, line.bank, f"{line.amount:.2f}"])
    return buffer.getvalue()


def _find_rail(columns: list[str]) -> Rail:
    for rail, reference in REFERENCE_COLUMN.items():
        if {reference, *_OTHER_COLUMNS} <= set(columns):
            return rail
    raise UnreadableFileError("this is not a settlement file of 1LINK or Raast")


def _read_line(rail: Rail, cells: dict[str, str], number: int) -> FileLine:
    reference = cells.get(REFERENCE_COLUMN[rail], "").strip()
    if rail is Rail.ONELINK_IBFT:
        reference = reference.upper().removeprefix(_RRN_PREFIX)
    amount = cells.get("amount", "").replace(",", "").strip()
    # What is being read, for the message if it is not valid.
    part = "reference"
    try:
        checked_reference = _REFERENCE[rail].validate_python(reference)
        part = "time"
        sent_at = _SENT_AT.validate_python(cells.get("sent_at", "").strip())
        part = "bank"
        bank = _BANK.validate_python(cells.get("to_bank", ""))
        part = "amount"
        checked_amount = _AMOUNT.validate_python(amount)
    except ValidationError as error:
        raise UnreadableFileError(f"line {number}: the {part} is not valid") from error
    return FileLine(checked_reference, sent_at, bank, checked_amount)
