import pytest
from pydantic import ValidationError

from app.core.config import Settings

URL = "postgresql+psycopg://crow:crow@localhost:5432/crow_test"


def test_a_model_needs_both_an_address_and_a_name() -> None:
    with pytest.raises(ValidationError, match="CROW_LLM_MODEL"):
        Settings.model_validate({"database_url": URL, "llm_url": "https://llm.test/v1"})
