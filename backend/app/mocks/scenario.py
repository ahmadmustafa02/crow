"""The demo case: Amir sends PKR 45,000 from Kestrel to HBL, and HBL never answers."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.correlation.rules import PAKISTAN_TIME

Record = dict[str, Any]

WALLET_NUMBER = "03001234417"
BENEFICIARY_IBAN = "PK36HABB0000123456787712"
RRN = "629814482913"
STAN = "482913"


@dataclass(frozen=True, slots=True)
class Records:
    """What each source holds."""

    wallet: list[Record]
    onelink: list[Record]
    raast: list[Record]


def stuck_transfer(debited_at: datetime) -> Records:
    """Build the records of one transfer that times out at the receiving bank."""

    def after(seconds: int) -> str:
        return (debited_at + timedelta(seconds=seconds)).astimezone(PAKISTAN_TIME).isoformat()

    transfer = {
        "transactionId": "1L-77120",
        "amount": "000004500000",
        "fromAccount": WALLET_NUMBER,
        "fromBank": "KESTREL",
        "toAccount": BENEFICIARY_IBAN,
        "toBank": "HBL",
        "rrn": RRN,
        "stan": STAN,
    }
    return Records(
        wallet=[
            {
                "transactionId": "KP-77120",
                "entryType": "DEBIT",
                "network": "1LINK",
                "postedAt": after(0),
                "amount": "45000.00",
                "wallet": WALLET_NUMBER,
                "institution": "KESTREL",
                "toAccount": BENEFICIARY_IBAN,
                "toBank": "HBL",
                "rrn": RRN,
                "stan": STAN,
            }
        ],
        onelink=[
            transfer | {"status": "FORWARDED", "statusTime": after(3)},
            transfer | {"status": "TIMEOUT", "statusTime": after(33), "responseCode": "91"},
        ],
        raast=[],
    )
