"""Bağlayıcı kayıt defteri. Yeni kanal eklemek için buraya bir satır eklenir."""
from __future__ import annotations

from .base import SalesConnector, SourceConnector
from .feed_source import FeedSourceConnector
from .manual_channel import ManualSalesConnector
from .sandbox import SandboxSalesConnector

SOURCE_CONNECTORS: dict[str, type[SourceConnector]] = {
    "feed": FeedSourceConnector,
}

SALES_CONNECTORS: dict[str, type[SalesConnector]] = {
    "manual": ManualSalesConnector,
    "sandbox": SandboxSalesConnector,
    # Planlanan (resmi API'si olan kanallar): "trendyol", "hepsiburada", "n11", "own_site"
}

# Panelde "yakında" olarak listelenen kanallar ve resmi entegrasyon yolları
PLANNED_CHANNELS = [
    {"code": "trendyol", "name": "Trendyol", "integration": "Resmi Partner API (Satıcı ID + API Key/Secret)"},
    {"code": "hepsiburada", "name": "Hepsiburada", "integration": "Resmi Merchant API (entegratör/satıcı başvurusu)"},
    {"code": "n11", "name": "N11", "integration": "Resmi API (API Key/Secret)"},
    {"code": "own_site", "name": "Kendi e-ticaret sitem", "integration": "Kendi API'niz veya altyapı sağlayıcısının API'si"},
]


def source_connector(channel, db) -> SourceConnector:
    return SOURCE_CONNECTORS[channel.connector](channel, db)


def sales_connector(channel, db) -> SalesConnector:
    return SALES_CONNECTORS[channel.connector](channel, db)
