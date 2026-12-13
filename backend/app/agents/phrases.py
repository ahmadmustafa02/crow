"""The sentences a reply may contain without proof (BR-22).

Each one greets, explains a next step or closes, and says nothing about the payment. The
check compares whole sentences, so a new phrase has to be added here before it can be used.
"""

GREETING = "Assalam o Alaikum."
THANKS = "Thank you for contacting us."
FOLLOWING_UP = "We are following this up and will write to you again."
CONTACT_US = "Please contact us if you cannot see it."
SORRY = "We are sorry for the delay."
ASK_RECIPIENT = "Please ask the recipient to check their account."

_FIXED = frozenset({GREETING, THANKS, FOLLOWING_UP, CONTACT_US, SORRY, ASK_RECIPIENT})


def reference_line(reference: str) -> str:
    return f"Ref {reference}."


def allowed_phrases(reference: str) -> frozenset[str]:
    """Return every sentence that needs no proof in a reply about this case."""
    return _FIXED | {reference_line(reference)}
