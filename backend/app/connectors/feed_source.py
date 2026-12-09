"""XML / CSV feed kaynak bağlayıcısı (Moda Yakamoz E-Depo için).

Moda Yakamoz'un XML bayilik feed'inin alan adları kamuya açık değildir; bu yüzden
alan eşlemesi tamamen yapılandırılabilir (Channel.config["mapping"]). Gerçek feed
örneği alındığında yalnızca eşleme güncellenir, kod değişmez.

Desteklenen yapılar:
  * İç içe (ürün → varyant listesi): Ticimax/İdeasoft tarzı feed'ler.
  * Düz (her satır bir varyant, model koduna göre gruplanır): `group_by` ile.

Feed kaynağı:
  * Credential "feed_url" (token içerebileceği için şifreli saklanır) veya
  * config["feed_path"]: sunucudaki yerel dosya (panelden yüklenen dışa aktarım).
"""
from __future__ import annotations

import csv
import io
import re
from collections import OrderedDict
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx
from lxml import etree

from ..config import get_settings
from ..security import get_credential
from .base import ConnectorError, SourceConnector, SourceProduct, SourceVariant

# Yaygın Türk e-ticaret XML biçimlerine göre hazır eşlemeler. Gerçek E-Depo feed'i
# geldiğinde doğrulanmalı / panelden düzenlenmelidir.
PRESETS: dict[str, dict] = {
    "nested_tr": {
        "format": "xml",
        "product_xpath": "//Urun",
        "fields": {
            "ref": "UrunKartiID",
            "name": "UrunAdi",
            "description": "Aciklama",
            "brand": "Marka",
            "category": "Kategori",
        },
        "images_xpath": "Resimler/Resim",
        "variant_xpath": "UrunSecenek/Secenek",
        "variant_fields": {
            "sku": "StokKodu",
            "barcode": "Barkod",
            "stock": "StokAdedi",
            "cost_price": "AlisFiyati",
            "list_price": "SatisFiyati",
            "size": "EkSecenekOzellik/Ozellik[@Tanim='Beden']/@Deger",
            "color": "EkSecenekOzellik/Ozellik[@Tanim='Renk']/@Deger",
        },
    },
    "flat_xml": {
        "format": "xml",
        "product_xpath": "//item",
        "group_by": "model_code",
        "fields": {
            "ref": "model_code",
            "name": "name",
            "description": "description",
            "brand": "brand",
            "category": "category",
        },
        "images_xpath": "images/image",
        "variant_fields": {
            "sku": "sku",
            "barcode": "barcode",
            "stock": "stock",
            "cost_price": "buying_price",
            "list_price": "price",
            "size": "size",
            "color": "color",
        },
    },
    "flat_csv": {
        "format": "csv",
        "delimiter": ";",
        "group_by": "ModelKodu",
        "fields": {
            "ref": "ModelKodu",
            "name": "UrunAdi",
            "description": "Aciklama",
            "brand": "Marka",
            "category": "Kategori",
        },
        "image_columns": ["Resim1", "Resim2", "Resim3", "Resim4", "Resim5"],
        "variant_fields": {
            "sku": "StokKodu",
            "barcode": "Barkod",
            "stock": "Stok",
            "cost_price": "AlisFiyati",
            "list_price": "SatisFiyati",
            "size": "Beden",
            "color": "Renk",
        },
    },
}


def parse_decimal(raw: str | None) -> Decimal | None:
    """'1.234,56' / '1234.56' / '1234,5 TL' biçimlerini çözer."""
    if raw is None:
        return None
    s = re.sub(r"[^\d,.\-]", "", str(raw).strip())
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")  # 1.234,56
        else:
            s = s.replace(",", "")  # 1,234.56
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def parse_int(raw: str | None) -> int:
    d = parse_decimal(raw)
    return max(0, int(d)) if d is not None else 0


def _clean(s: str | None) -> str:
    return (s or "").strip()


class FeedSourceConnector(SourceConnector):
    def mapping(self) -> dict:
        cfg = self.channel.config or {}
        m = cfg.get("mapping")
        if isinstance(m, dict) and m:
            return m
        return PRESETS[cfg.get("preset", "nested_tr")]

    # ------------------------------------------------------------ indirme
    def _load_bytes(self) -> bytes:
        cfg = self.channel.config or {}
        url = get_credential(self.db, self.channel.id, "feed_url") if self.channel.id else None
        if url:
            return self._download(url)
        path = cfg.get("feed_path")
        if path:
            p = Path(path)
            if not p.is_file():
                raise ConnectorError(f"Feed dosyası bulunamadı: {path}", retryable=False)
            return p.read_bytes()
        raise ConnectorError(
            "Feed adresi tanımlı değil. Kanal ayarlarından E-Depo XML/CSV adresini girin.", retryable=False
        )

    def _download(self, url: str) -> bytes:
        s = get_settings()
        buf = bytearray()
        try:
            with httpx.stream("GET", url, timeout=s.feed_timeout, follow_redirects=True) as r:
                if r.status_code in (401, 403):
                    raise ConnectorError(f"Feed erişimi reddedildi (HTTP {r.status_code})", retryable=False)
                r.raise_for_status()
                for chunk in r.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) > s.feed_max_bytes:
                        raise ConnectorError("Feed boyutu sınırı aşıldı", retryable=False)
        except httpx.HTTPError as e:
            raise ConnectorError(f"Feed indirilemedi: {e}") from e
        return bytes(buf)

    # ------------------------------------------------------------ ayrıştırma
    def fetch_catalog(self) -> Iterable[SourceProduct]:
        data = self._load_bytes()
        return parse_feed(data, self.mapping())


def parse_feed(data: bytes, m: dict) -> list[SourceProduct]:
    if m.get("format", "xml") == "csv":
        return _parse_csv(data, m)
    return _parse_xml(data, m)


def _xstr(node, expr: str | None) -> str:
    if not expr:
        return ""
    res = node.xpath(f"string({expr})")
    return _clean(str(res))


def _parse_xml(data: bytes, m: dict) -> list[SourceProduct]:
    # XXE ve ağ erişimine karşı güvenli ayrıştırıcı
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, recover=False)
    try:
        root = etree.fromstring(data, parser)
    except etree.XMLSyntaxError as e:
        raise ConnectorError(f"XML ayrıştırılamadı: {e}", retryable=False) from e

    f = m.get("fields", {})
    vf = m.get("variant_fields", {})
    nodes = root.xpath(m["product_xpath"])

    def images_of(node) -> list[str]:
        out = []
        expr = m.get("images_xpath")
        if expr:
            for im in node.xpath(expr):
                val = im if isinstance(im, str) else (im.text or "")
                val = _clean(str(val))
                if val and val not in out:
                    out.append(val)
        return out

    def variant_of(vnode, ref: str) -> SourceVariant:
        size, color = _xstr(vnode, vf.get("size")), _xstr(vnode, vf.get("color"))
        barcode = _xstr(vnode, vf.get("barcode"))
        sku = _xstr(vnode, vf.get("sku")) or barcode or "-".join(x for x in (ref, color, size) if x)
        return SourceVariant(
            sku=sku,
            barcode=barcode,
            size=size,
            color=color,
            stock=parse_int(_xstr(vnode, vf.get("stock"))),
            cost_price=parse_decimal(_xstr(vnode, vf.get("cost_price"))),
            list_price=parse_decimal(_xstr(vnode, vf.get("list_price"))),
        )

    products: OrderedDict[str, SourceProduct] = OrderedDict()
    group_by = m.get("group_by")
    for node in nodes:
        ref = _xstr(node, f.get("ref"))
        if group_by:
            ref = _xstr(node, group_by) or ref
        if not ref:
            continue
        p = products.get(ref)
        if p is None:
            p = SourceProduct(
                ref=ref,
                name=_xstr(node, f.get("name")),
                description=_xstr(node, f.get("description")),
                brand=_xstr(node, f.get("brand")),
                category=_xstr(node, f.get("category")),
                images=images_of(node),
            )
            products[ref] = p
        if group_by:
            p.variants.append(variant_of(node, ref))
            for im in images_of(node):
                if im not in p.images:
                    p.images.append(im)
        else:
            vexpr = m.get("variant_xpath")
            vnodes = node.xpath(vexpr) if vexpr else [node]
            for vn in vnodes:
                p.variants.append(variant_of(vn, ref))
    return list(products.values())


def _parse_csv(data: bytes, m: dict) -> list[SourceProduct]:
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text), delimiter=m.get("delimiter", ";"))
    f, vf = m.get("fields", {}), m.get("variant_fields", {})
    group_by = m.get("group_by") or f.get("ref")
    products: OrderedDict[str, SourceProduct] = OrderedDict()

    def col(row, key):
        return _clean(row.get(key, "")) if key else ""

    for row in reader:
        ref = col(row, group_by)
        if not ref:
            continue
        p = products.get(ref)
        if p is None:
            p = SourceProduct(
                ref=ref,
                name=col(row, f.get("name")),
                description=col(row, f.get("description")),
                brand=col(row, f.get("brand")),
                category=col(row, f.get("category")),
            )
            products[ref] = p
        for c in m.get("image_columns", []):
            v = col(row, c)
            if v and v not in p.images:
                p.images.append(v)
        size, color, barcode = col(row, vf.get("size")), col(row, vf.get("color")), col(row, vf.get("barcode"))
        p.variants.append(
            SourceVariant(
                sku=col(row, vf.get("sku")) or barcode or "-".join(x for x in (ref, color, size) if x),
                barcode=barcode,
                size=size,
                color=color,
                stock=parse_int(col(row, vf.get("stock"))),
                cost_price=parse_decimal(col(row, vf.get("cost_price"))),
                list_price=parse_decimal(col(row, vf.get("list_price"))),
            )
        )
    return list(products.values())
