"""Kanal formatına uygun başlık/açıklama üretimi."""
from __future__ import annotations

import hashlib
import html
import json
import re

DEFAULT_TITLE_TEMPLATE = "{brand} {name} {color} {size} Beden"
DEFAULT_FOOTER = "Ürün yeni ve etiketlidir. Siparişleriniz özenle paketlenip kargoya verilir."

_URL = re.compile(r"(https?://\S+|www\.\S+)", re.I)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
_PHONE = re.compile(r"(\+?90[\s-]?)?0?\(?5\d{2}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}")
_TAG = re.compile(r"<[^>]+>")


def strip_html(s: str) -> str:
    s = re.sub(r"<\s*(br|/p|/li|/div)\s*/?>", "\n", s or "", flags=re.I)
    s = html.unescape(_TAG.sub("", s))
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", s)).strip()


def sanitize_for_marketplace(s: str) -> str:
    """Pazaryeri dışına yönlendirme sayılabilecek link, e-posta ve telefonları temizler
    (Dolap kuralları alıcıyı platform dışına yönlendirmeyi yasaklar)."""
    s = _URL.sub("", s)
    s = _EMAIL.sub("", s)
    s = _PHONE.sub("", s)
    return re.sub(r"[ \t]{2,}", " ", s).strip()


def build_title(product, variant, cfg: dict) -> str:
    tpl = cfg.get("title_template") or DEFAULT_TITLE_TEMPLATE
    max_len = int(cfg.get("title_max_length") or 60)
    t = tpl.format(
        brand=product.brand or "",
        name=product.name or "",
        color=variant.color or "",
        size=variant.size or "",
        category=(product.category or "").split(">")[-1].strip(),
    )
    if not variant.size:
        t = re.sub(r"\bBeden\b", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = sanitize_for_marketplace(t)
    if len(t) > max_len:
        t = t[:max_len].rsplit(" ", 1)[0]
    return t


def build_description(product, variant, cfg: dict) -> str:
    body = sanitize_for_marketplace(strip_html(product.description))
    lines = [body] if body else []
    facts = []
    if variant.size:
        facts.append(f"Beden: {variant.size}")
    if variant.color:
        facts.append(f"Renk: {variant.color}")
    if product.brand:
        facts.append(f"Marka: {product.brand}")
    facts.append("Durum: Yeni / Etiketli")
    lines.append("\n".join(facts))
    lines.append(cfg.get("description_footer") or DEFAULT_FOOTER)
    max_len = int(cfg.get("description_max_length") or 2000)
    return "\n\n".join(lines)[:max_len]


def content_hash(title: str, description: str, images: list[str], attrs: dict) -> str:
    raw = json.dumps([title, description, images, attrs], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()
