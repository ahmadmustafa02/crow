import httpx
from pydantic import HttpUrl

from app.adapters.registry import enabled_adapters
from app.core.config import Settings
from app.domain.enums import SourceSystem


def test_only_sources_with_an_address_are_enabled(settings: Settings) -> None:
    unset = {"wallet_url": None, "onelink_url": None, "raast_url": None}
    none = settings.model_copy(update=unset)
    one = none.model_copy(update={"onelink_url": HttpUrl("http://source.test/status")})

    assert enabled_adapters(none, httpx.AsyncClient()) == []
    [adapter] = enabled_adapters(one, httpx.AsyncClient())
    assert adapter.source_system is SourceSystem.ONELINK
