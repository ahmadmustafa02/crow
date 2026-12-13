"""Which days count as working days (BR-38).

Public holidays are those of the Cabinet Division's circular No. 10-01/2025-Min-II of
19 January 2026, with the Islamic dates as later notified once the moon was sighted. Bank
holidays are included, because banks do not work complaints on them.

shortcut: a fixed table for 2026 only; maintaining the calendar from a screen (FR-M15.3)
replaces it. Add the next year's dates before its first case could reach them.
"""

from datetime import date

_SATURDAY = 5

HOLIDAYS = frozenset(
    {
        date(2026, 1, 1),  # Bank holiday
        date(2026, 2, 5),  # Kashmir Solidarity Day
        date(2026, 2, 18),  # Bank holiday for Zakat deduction
        date(2026, 3, 20),  # Eid ul Fitr
        date(2026, 3, 21),  # Eid ul Fitr
        date(2026, 3, 23),  # Pakistan Day
        date(2026, 5, 1),  # Labour Day
        date(2026, 5, 26),  # Eid ul Adha
        date(2026, 5, 27),  # Eid ul Adha
        date(2026, 5, 28),  # Eid ul Adha, Youm-e-Takbeer
        date(2026, 6, 25),  # Ashura (9 Muharram)
        date(2026, 6, 26),  # Ashura (10 Muharram)
        date(2026, 7, 1),  # Bank holiday
        date(2026, 8, 14),  # Independence Day
        date(2026, 8, 26),  # Eid Milad un Nabi
        date(2026, 11, 9),  # Iqbal Day
        date(2026, 12, 25),  # Quaid-e-Azam Day
    }
)


def is_working_day(day: date) -> bool:
    return day.weekday() < _SATURDAY and day not in HOLIDAYS
