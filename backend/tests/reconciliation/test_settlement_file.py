from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.domain.enums import Rail
from app.reconciliation import settlement_file
from app.reconciliation.settlement_file import (
    FileLine,
    UnreadableFileError,
    read_file,
    write_file,
)

HEADER = "rrn,sent_at,to_bank,amount\n"
GOOD = "RRN121400000001,2026-12-14T09:15:00+05:00,HBL,5000.00\n"
LINE = FileLine("121400000001", datetime(2026, 12, 14, 4, 15, tzinfo=UTC), "HBL", Decimal(5000))


@pytest.mark.parametrize("rail", [Rail.ONELINK_IBFT, Rail.RAAST])
def test_reads_what_it_writes(rail: Rail) -> None:
    file = read_file(write_file(rail, [LINE]))

    assert (file.rail, file.day, file.lines) == (rail, date(2026, 12, 14), [LINE])


@pytest.mark.parametrize(
    "content",
    [
        HEADER + GOOD,
        "﻿" + HEADER + GOOD + "\n,,,\n",
        (HEADER + GOOD).replace("\n", "\r\n").replace(",", ";"),
        "Amount,To_Bank, RRN ,sent_at\n5000,hbl,121400000001,2026-12-14T09:15:00+05:00\n",
        HEADER + 'RRN121400000001,2026-12-14T09:15:00+05:00,HBL,"5,000.00"\n',
    ],
)
def test_reads_what_a_spreadsheet_makes_of_it(content: str) -> None:
    assert read_file(content).lines == [LINE]


def test_day_is_the_one_in_pakistan_that_most_payments_are_from() -> None:
    late = "RRN121400000002,2026-12-14T23:30:00+05:00,HBL,1\n"
    later = "RRN121400000003,2026-12-15T00:01:00+05:00,HBL,1\n"

    assert read_file(HEADER + later + GOOD + late).day == date(2026, 12, 14)


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        ("", "not a settlement file"),
        ("name,marks\nAli,90\n", "not a settlement file"),
        (HEADER, "no payments"),
        (HEADER + GOOD + GOOD.replace("5000.00", "many"), "line 3: the amount"),
        (HEADER + GOOD.replace("5000.00", "-5"), "line 2: the amount"),
        (HEADER + GOOD.replace("5000.00", "NaN"), "line 2: the amount"),
        (HEADER + GOOD.replace("RRN121400000001", "1.214E+11"), "line 2: the reference"),
        (HEADER + GOOD.replace("2026-12-14T09:15:00+05:00", "12/14/2026"), "line 2: the time"),
        (HEADER + GOOD.replace("HBL", ""), "line 2: the bank"),
        (HEADER + "RRN121400000001\n", "line 2: the time"),
        (HEADER + "x" * 200_000, "not a CSV file"),
    ],
)
def test_refuses_the_whole_file_and_says_where_it_is_wrong(content: str, problem: str) -> None:
    with pytest.raises(UnreadableFileError, match=problem):
        read_file(content)


def test_refuses_a_file_that_is_too_long(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settlement_file, "MAX_LINES", 2)

    with pytest.raises(UnreadableFileError, match="more than 2 payments"):
        read_file(HEADER + GOOD * 3)
