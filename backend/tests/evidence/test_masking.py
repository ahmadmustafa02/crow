import pytest

from app.evidence.masking import mask_account, mask_text


@pytest.mark.parametrize(
    ("account", "shown"),
    [
        ("PK36HABB0000123456787712", "********************7712"),
        ("03001234417", "*******4417"),
        ("1234", "**34"),
    ],
)
def test_account(account: str, shown: str) -> None:
    assert mask_account(account) == shown


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("to PK36 HABB 0000 1234 5678 7712 today", "to ********************7712 today"),
        ("call 0300-1234567.", "call ********567."),
        ("call +92 300 1234567", "call *********567"),
        ("CNIC 35202-1234567-9", "CNIC ************9"),
        ("account 00123456789", "account *******6789"),
        ("PKR 45,000 on 13 Dec 2026, ref CRW-000001", "PKR 45,000 on 13 Dec 2026, ref CRW-000001"),
    ],
)
def test_text(text: str, shown: str) -> None:
    assert mask_text(text) == shown
