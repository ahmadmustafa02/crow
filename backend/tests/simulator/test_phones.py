from datetime import UTC, datetime, timedelta

from app.simulator.phones import LIFETIME, MAX_PHONES, Phones

NOW = datetime(2026, 12, 15, 12, tzinfo=UTC)


def test_code_ends() -> None:
    phones = Phones()
    phone = phones.add(NOW)

    assert phones.find(phone.code, NOW + LIFETIME - timedelta(seconds=1)) is phone
    assert phones.find(phone.code, NOW + LIFETIME) is None


def test_oldest_code_makes_room() -> None:
    phones = Phones()
    codes = [phones.add(NOW).code for _ in range(MAX_PHONES + 1)]

    assert len(set(codes)) == len(codes)
    assert phones.find(codes[0], NOW) is None
    assert phones.find(codes[1], NOW) is not None
