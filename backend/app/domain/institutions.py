"""Names customers know institutions by."""

NAMES = {
    "ALFALAH": "Bank Alfalah",
    "EASYPAISA": "Easypaisa",
    "HBL": "HBL",
    "JAZZCASH": "JazzCash",
    "KESTREL": "Kestrel",
    "MCB": "MCB",
    "MEEZAN": "Meezan Bank",
    "SADAPAY": "SadaPay",
    "UBL": "UBL",
}


def name_of(code: str) -> str:
    return NAMES.get(code, code)
