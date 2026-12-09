"use client";
import { useState } from "react";
import { Badge, Empty, Modal, Notice, PageHeader, Pager } from "@/components/ui";
import { useData } from "@/components/useData";
import { api } from "@/lib/api";
import { date, LISTING_STATUS, money, n } from "@/lib/format";

export default function Products() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<number | null>(null);
  const { data, error, reload } = useData(`/products?q=${encodeURIComponent(query)}&status=${status}&page=${page}&page_size=50`);
  const { data: ch } = useData("/channels");
  const chName = (id: string) => ch?.channels.find((c: any) => String(c.id) === id)?.name || id;

  return (
    <>
      <PageHeader title="Ürün Yönetimi" desc="E-Depo'dan otomatik aktarılan ürünler. Ürünler model koduyla, varyantlar SKU ile eşleşir; aynı ürün iki kez aktarılmaz." />
      <form className="row" onSubmit={(e) => { e.preventDefault(); setPage(1); setQuery(q); }}>
        <input placeholder="Ürün adı, model kodu, SKU veya barkod" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: 1, minWidth: 220 }} />
        <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">Tümü</option>
          <option value="active">Satışa uygun</option>
          <option value="inactive">E-Depo'da yok</option>
          <option value="excluded">Satış dışı bırakılan</option>
        </select>
        <button className="btn">Ara</button>
      </form>
      {error && <Notice kind="bad">{error}</Notice>}
      <div className="table-wrap section">
        <table>
          <thead><tr><th></th><th>Ürün</th><th>Model</th><th className="num">Varyant</th><th className="num">E-Depo stok</th><th>Satıştaki ilan</th><th>Durum</th><th>Güncellendi</th></tr></thead>
          <tbody>
            {data?.items.map((p: any) => (
              <tr key={p.id} style={{ cursor: "pointer" }} onClick={() => setOpenId(p.id)}>
                <td className="thumb">{p.image && <img src={p.image} alt="" loading="lazy" referrerPolicy="no-referrer" />}</td>
                <td><strong>{p.name}</strong><div className="muted small">{p.brand} · {p.category}</div></td>
                <td className="mono">{p.source_ref}</td>
                <td className="num">{p.variant_count}</td>
                <td className="num">{n(p.total_stock)}</td>
                <td className="small">{Object.entries(p.listings).map(([cid, c]) => <div key={cid}>{chName(cid)}: {String(c)}</div>)}</td>
                <td>{p.excluded ? <Badge value="skipped" label="Satış dışı" /> : p.is_active ? <Badge value="active" label="E-Depo'da" /> : <Badge value="warning" label="E-Depo'da yok" />}</td>
                <td className="small">{date(p.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.items.length && <Empty>Ürün yok. Kanal Yönetimi'nden E-Depo feed'ini tanımlayıp senkronizasyonu başlatın.</Empty>}
      </div>
      {data && <Pager page={page} total={data.total} size={50} onPage={setPage} />}
      {openId && <ProductModal id={openId} onClose={() => { setOpenId(null); reload(); }} chName={chName} />}
    </>
  );
}

function ProductModal({ id, onClose, chName }: { id: number; onClose: () => void; chName: (id: string) => string }) {
  const { data: p, reload } = useData(`/products/${id}`);
  const [msg, setMsg] = useState("");
  async function toggleExclude() {
    await api(`/products/${id}`, { method: "PATCH", json: { excluded: !p.excluded } });
    reload();
  }
  async function setPrice(vid: number, field: "manual_price" | "min_price", value: string) {
    try {
      const body = value.trim() === "" ? { [`clear_${field}`]: true } : { [field]: value.replace(",", ".") };
      await api(`/variants/${vid}`, { method: "PATCH", json: body });
      setMsg("Kaydedildi. Bir sonraki senkronizasyonda kanallara yansır.");
      reload();
    } catch (e: any) {
      setMsg(e.message);
    }
  }
  return (
    <Modal title={p?.name || "Ürün"} onClose={onClose}>
      {!p ? <p>Yükleniyor…</p> : (
        <>
          <div className="img-strip">{p.images.map((u: string) => <img key={u} src={u} alt="" referrerPolicy="no-referrer" />)}</div>
          <p className="muted small">{p.brand} · {p.category} · Model {p.source_ref}</p>
          <div className="row">
            <button className="btn" onClick={toggleExclude}>{p.excluded ? "Satışa geri al" : "Tüm kanallarda satış dışı bırak"}</button>
          </div>
          {msg && <Notice kind="info">{msg}</Notice>}
          <div className="table-wrap section">
            <table>
              <thead><tr><th>SKU / Barkod</th><th>Renk / Beden</th><th className="num">Stok</th><th className="num">Rezerv</th><th className="num">Alış</th><th>Sabit fiyat</th><th>Taban fiyat</th><th>İlanlar</th></tr></thead>
              <tbody>
                {p.variants.map((v: any) => (
                  <tr key={v.id}>
                    <td className="mono">{v.sku}<div className="muted">{v.barcode}</div></td>
                    <td>{v.color} / {v.size}</td>
                    <td className="num">{v.source_stock}</td>
                    <td className="num">{v.reserved}</td>
                    <td className="num">{money(v.cost_price)}</td>
                    <td><input defaultValue={v.manual_price ?? ""} placeholder="otomatik" size={7} onBlur={(e) => e.target.value !== String(v.manual_price ?? "") && setPrice(v.id, "manual_price", e.target.value)} /></td>
                    <td><input defaultValue={v.min_price ?? ""} placeholder="—" size={7} onBlur={(e) => e.target.value !== String(v.min_price ?? "") && setPrice(v.id, "min_price", e.target.value)} /></td>
                    <td className="small">{v.listings.map((l: any) => (
                      <div key={l.id}>{chName(String(l.channel_id))}: <Badge value={l.status} label={LISTING_STATUS[l.status]} /> {l.published_price && money(l.published_price)}</div>
                    ))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted small">Sabit fiyat başabaşın altındaysa ilan zararına satış koruması nedeniyle otomatik olarak durdurulur.</p>
          <details><summary>Kaynak açıklama</summary><pre className="small" style={{ whiteSpace: "pre-wrap" }}>{p.description}</pre></details>
        </>
      )}
    </Modal>
  );
}
