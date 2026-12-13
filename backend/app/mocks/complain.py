"""Submit Amir's complaint about the demo transfer: ``python -m app.mocks.complain``."""

import argparse
from datetime import UTC, datetime
from typing import Any

import httpx

from app.mocks.scenario import BENEFICIARY_IBAN, WALLET_NUMBER, Record


def complaint_about(debit: Record, received_at: datetime) -> dict[str, Any]:
    return {
        "external_id": "WA-77120",
        "customer_reference": "KP-CUS-10492",
        "channel": "whatsapp",
        "received_at": received_at.isoformat(),
        "sla_category": "category_b",
        "text": "I sent Rs 45,000 to my brother's HBL account and it has not arrived.",
        "amount": debit["amount"],
        "transaction_at": debit["postedAt"],
        "sender_account": WALLET_NUMBER,
        "beneficiary_account": BENEFICIARY_IBAN,
        "counterparty_institution": "HBL",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--sources", default="http://localhost:8001")
    args = parser.parse_args()

    ledger = httpx.get(f"{args.sources}/mock/wallet/ledger").raise_for_status().json()
    complaint = complaint_about(ledger[0], datetime.now(UTC))
    case = httpx.post(f"{args.api}/complaints", json=complaint).raise_for_status().json()["case"]
    print(f"{case['reference']}: {case['status']}, link score {case['link_score']}")
    print(f"{args.api}/cases/{case['id']}")


if __name__ == "__main__":
    main()
