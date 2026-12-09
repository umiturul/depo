"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Badge, Empty, Modal, Notice, PageHeader, Pager } from "@/components/ui";
import { useData } from "@/components/useData";
import { api } from "@/lib/api";
import { date, money, ORDER_STATUS } from "@/lib/format";

function OrdersInner() {
  const sp = useSearchParams();
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<number | null>(sp.get("id") ? Number(sp.get("id")) : null);
  const [showNew, setShowNew] = useState(false);
  const { data, error, reload } = useData(`/orders?status=${status}&q=${encodeURIComponent(query)}&page=${page}`);
  return (
    <>
      <PageHeader title="Sipariş Yönetimi"
        desc="Her sipariş kaydedildiği anda stok rezerve edilir ve tüm kanallardaki stok yeniden hesaplanır. İptal/iadede rezervasyon serbest bırakılır."
        actions={<button className="btn primary" onClick={() => setShowNew(true)}>+ Dolap siparişi gir</button>} />
      <Notice kind="info">Dolap'ın resmî sipariş API'si bulunmadığından Dolap siparişleri otomatik çekilemez. Dolap'tan sipariş bildirimi geldiğinde buradan girin (≈30 sn); rezervasyon ve stok güncellemesi otomatik yapılır.</Notice>
      <form className="row" onSubmit={(e) => { e.preventDefault(); setPage(1); setQuery(q); }}>
        <input placeholder="Sipariş no veya müşteri" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: 1, minWidth: 200 }} />
        <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">Tüm durumlar</option>
          {Object.entries(ORDER_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <button className="btn">Ara</button>
      </form>
      {error && <Notice kind="bad">{error}</Notice>}
      <div className="table-wrap section">
        <table>
          <thead><tr><th>Sipariş</th><th>Kanal</th><th>Müşteri</th><th className="num">Adet</th><th className="num">Tutar</th><th>Durum</th><th>Tarih</th></tr></thead>
          <tbody>
            {data?.items.map((o: any) => (
              <tr key={o.id} style={{ cursor: "pointer" }} onClick={() => setOpenId(o.id)}>
                <td className="mono">{o.external_id}</td><td>{o.channel}</td><td>{o.customer_name || "—"}</td>
                <td className="num">{o.item_count}</td><td className="num">{money(o.total_amount)}</td>
                <td><Badge value={o.status} label={ORDER_STATUS[o.status]} /> {o.oversold && <Badge value="critical" label="Stok yetersiz" />}</td>
                <td className="small">{date(o.ordered_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.items.length && <Empty>Sipariş yok.</Empty>}
      </div>
      {data && <Pager page={page} total={data.total} size={50} onPage={setPage} />}
      {openId && <OrderModal id={openId} onClose={() => { setOpenId(null); reload(); }} />}
      {showNew && <NewOrder onClose={(created) => { setShowNew(false); if (created) reload(); }} />}
    </>
  );
}

function OrderModal({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: o, reload } = useData(`/orders/${id}`);
  const [cargo, setCargo] = useState("");
  const [err, setErr] = useState("");
  async function go(status: string) {
    if ((status === "cancelled" || status === "returned") && !confirm(`Sipariş "${ORDER_STATUS[status]}" olarak işaretlensin mi? Rezervasyon serbest bırakılır.`)) return;
    try {
      await api(`/orders/${id}/status`, { method: "POST", json: { status, cargo_tracking: cargo } });
      setErr("");
      reload();
    } catch (e: any) { setErr(e.message); }
  }
  return (
    <Modal title={`Sipariş ${o?.external_id ?? ""}`} onClose={onClose}>
      {!o ? <p>Yükleniyor…</p> : (
        <>
          <p><Badge value={o.status} label={ORDER_STATUS[o.status]} /> · {o.channel} · {date(o.ordered_at)}</p>
          {o.oversold && <Notice kind="bad">Bu sipariş için kaynak stok yetersizdi. Moda Yakamoz ile stok teyidi yapın; tedarik edilemiyorsa iptal edin.</Notice>}
          <div className="table-wrap">
            <table>
              <thead><tr><th>Ürün</th><th>SKU</th><th>Renk/Beden</th><th className="num">Adet</th><th className="num">Birim</th><th className="num">Alış</th></tr></thead>
              <tbody>{o.items.map((i: any, k: number) => (
                <tr key={k}><td>{i.product_name}{!i.variant_id && <> <Badge value="error" label="Eşleşmedi" /></>}</td><td className="mono">{i.sku}</td><td>{i.color} / {i.size}</td>
                  <td className="num">{i.quantity}</td><td className="num">{money(i.unit_price)}</td><td className="num">{money(i.unit_cost)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <table className="section"><tbody>
            <tr><td>Tutar</td><td className="num">{money(o.total_amount)}</td></tr>
            <tr><td>Komisyon</td><td className="num">−{money(o.commission_amount)}</td></tr>
            <tr><td>Kargo</td><td className="num">−{money(o.shipping_cost)}</td></tr>
            <tr><td>Alış maliyeti</td><td className="num">−{money(o.cost_amount)}</td></tr>
            <tr><td><strong>Tahmini net kâr</strong></td><td className="num"><strong>{money(o.net_profit)}</strong></td></tr>
            {o.cargo_tracking && <tr><td>Kargo takip</td><td className="num mono">{o.cargo_tracking}</td></tr>}
          </tbody></table>
          {o.allowed_status.length > 0 && (
            <div className="section">
              <h3>Durumu güncelle</h3>
              {o.allowed_status.includes("shipped") && <input placeholder="Kargo takip no (opsiyonel)" value={cargo} onChange={(e) => setCargo(e.target.value)} />}
              <div className="row section">
                {o.allowed_status.map((s: string) => (
                  <button key={s} className={`btn ${s === "cancelled" || s === "returned" ? "danger" : ""}`} onClick={() => go(s)}>{ORDER_STATUS[s]}</button>
                ))}
              </div>
            </div>
          )}
          {err && <Notice kind="bad">{err}</Notice>}
        </>
      )}
    </Modal>
  );
}

function NewOrder({ onClose }: { onClose: (created: boolean) => void }) {
  const { data: ch } = useData("/channels");
  const sales = ch?.channels.filter((c: any) => c.kind === "sales") || [];
  const [channelId, setChannelId] = useState<string>("");
  const [ext, setExt] = useState("");
  const [customer, setCustomer] = useState("");
  const [address, setAddress] = useState("");
  const [total, setTotal] = useState("");
  const [items, setItems] = useState([{ sku: "", quantity: 1, unit_price: "" }]);
  const [err, setErr] = useState("");
  useEffect(() => { if (!channelId && sales.length) setChannelId(String(sales.find((c: any) => c.code === "dolap")?.id ?? sales[0].id)); }, [sales, channelId]);

  async function submit() {
    try {
      const r = await api("/orders/manual", { method: "POST", json: {
        channel_id: Number(channelId), external_id: ext, customer_name: customer, shipping_address: address,
        total_amount: total ? total.replace(",", ".") : null,
        items: items.map((i) => ({ sku: i.sku.trim(), barcode: /^\d{8,14}$/.test(i.sku.trim()) ? i.sku.trim() : "", quantity: Number(i.quantity), unit_price: String(i.unit_price).replace(",", ".") || "0" })),
      } });
      if (r.oversold) alert("Sipariş kaydedildi ancak stok yetersiz! Uyarılar sayfasını kontrol edin.");
      onClose(true);
    } catch (e: any) { setErr(e.message); }
  }
  return (
    <Modal title="Sipariş gir" onClose={() => onClose(false)}>
      <div className="form-grid">
        <label className="field">Kanal<select value={channelId} onChange={(e) => setChannelId(e.target.value)}>{sales.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <label className="field">Sipariş no<input value={ext} onChange={(e) => setExt(e.target.value)} required /></label>
        <label className="field">Müşteri<input value={customer} onChange={(e) => setCustomer(e.target.value)} /></label>
        <label className="field">Toplam tutar (boşsa hesaplanır)<input inputMode="decimal" value={total} onChange={(e) => setTotal(e.target.value)} /></label>
      </div>
      <label className="field section">Teslimat adresi<textarea value={address} onChange={(e) => setAddress(e.target.value)} /></label>
      <h3 className="section">Kalemler</h3>
      {items.map((it, k) => (
        <div className="row" key={k} style={{ marginBottom: 8 }}>
          <input placeholder="SKU veya barkod" value={it.sku} onChange={(e) => setItems(items.map((x, j) => j === k ? { ...x, sku: e.target.value } : x))} style={{ flex: 2 }} />
          <input type="number" min={1} value={it.quantity} onChange={(e) => setItems(items.map((x, j) => j === k ? { ...x, quantity: Number(e.target.value) } : x))} style={{ width: 70 }} />
          <input placeholder="Birim fiyat" inputMode="decimal" value={it.unit_price} onChange={(e) => setItems(items.map((x, j) => j === k ? { ...x, unit_price: e.target.value } : x))} style={{ width: 110 }} />
          {items.length > 1 && <button className="btn ghost" onClick={() => setItems(items.filter((_, j) => j !== k))}>✕</button>}
        </div>
      ))}
      <button className="btn" onClick={() => setItems([...items, { sku: "", quantity: 1, unit_price: "" }])}>+ Kalem</button>
      {err && <Notice kind="bad">{err}</Notice>}
      <div className="row section"><button className="btn primary" onClick={submit} disabled={!ext || !channelId}>Kaydet ve stok ayır</button></div>
    </Modal>
  );
}

export default function Orders() {
  return <Suspense><OrdersInner /></Suspense>;
}
