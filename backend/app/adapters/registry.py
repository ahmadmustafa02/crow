"""Which sources are enabled."""

import httpx

from app.adapters.base import SourceAdapter
from app.adapters.onelink import OneLinkAdapter
from app.adapters.raast import RaastAdapter
from app.adapters.wallet import WalletAdapter
from app.core.config import Settings


def enabled_adapters(settings: Settings, client: httpx.AsyncClient) -> list[SourceAdapter]:
    """Build an adapter for every source that has an address configured."""
    sources = (
        (WalletAdapter, settings.wallet_url),
        (OneLinkAdapter, settings.onelink_url),
        (RaastAdapter, settings.raast_url),
    )
    return [adapter(client, str(url)) for adapter, url in sources if url is not None]
