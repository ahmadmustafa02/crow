from uuid import uuid4

from app.approvals.content import content_hash
from app.domain.enums import ComplaintChannel

CASE = uuid4()
SMS = ComplaintChannel.SMS


def test_same_content_has_the_same_hash() -> None:
    assert content_hash(CASE, SMS, "سلام") == content_hash(CASE, SMS, "سلام")


def test_any_change_gives_another_hash() -> None:
    hashes = {
        content_hash(CASE, SMS, "Hello."),
        content_hash(CASE, SMS, "Hello. "),
        content_hash(CASE, ComplaintChannel.EMAIL, "Hello."),
        content_hash(uuid4(), SMS, "Hello."),
    }

    assert len(hashes) == 4
