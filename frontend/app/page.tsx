"use client";
import Link from "next/link";
import { Badge, Notice, PageHeader, Stat } from "@/components/ui";
import { useData } from "@/components/useData";
import { date, LISTING_STATUS, MODE, money, n, ORDER_STATUS } from "@/lib/format";

export default function Overview() {
  const { data: d, error } = useData("/dashboard");
  if (error) return <Notice kind="bad">{error}</Notice>;
  if (!d) return <p className="muted">Yükleniyor…</p>;
  return (
    <>
      <PageHeader title="Genel Bakış" desc={<>Son E-Depo senkronizasyonu: {date(d.last_catalog_sync)}</>} />
      {d.urgent_tasks > 0 && (
        <Notice kind="warn">
          <strong>{d.urgent_tasks} acil Dolap işlemi bekliyor.</strong> Stoğu biten ilanları satışa kapatmak fazla satışı önler.{" "}
          <Link href="/islemler">İşlem kuyruğuna git →</Link>
        </Notice>
      )}
      <div className="grid grid-stats">
        <Stat label="Toplam ürün" value={n(d.total_products)} hint={`${n(d.total_variants)} varyant`} />
        <Stat label="Aktif ilanlar" value={n(d.active_listings)} hint="Kanalda satışta (doğrulanmış)" />
        <Stat label="Satışa açık stok" value={n(d.sellable_stock)} hint="Rezerv ve güvenlik payı düşülmüş" />
        <Stat label="Günlük sipariş" value={n(d.daily_orders)} />
        <Stat label="Günlük ciro" value={money(d.daily_revenue)} />
        <Stat label="Tahmini net kâr (bugün)" value={money(d.daily_net_profit)} tone={Number(d.daily_net_profit) < 0 ? "bad" : undefined} />
        <Stat label="Senkronizasyon hataları" value={n(d.sync_errors)} tone={d.sync_errors ? "bad" : "good"} />
        <Stat label="Stok uyuşmazlıkları" value={n(d.stock_mismatches)} tone={d.stock_mismatches ? "warn" : "good"}
          hint={<Link href="/stok?sorunlu=1">Ayrıntı</Link>} />
        <Stat label="Bekleyen manuel işlem" value={n(d.open_tasks)} tone={d.urgent_tasks ? "warn" : undefined}
          hint={`${n(d.urgent_tasks)} acil`} />
      </div>

      <div className="grid grid-2 section">
        <div className="card">
          <h2>Kanallar</h2>
          <table>
            <thead><tr><th>Kanal</th><th>Bağlantı</th><th>İlanlar</th><th>Son senk.</th></tr></thead>
            <tbody>
              {d.channels.map((c: any) => (
                <tr key={c.id}>
                  <td>{c.name} {!c.is_active && <Badge value="skipped" label="Pasif" />}</td>
                  <td className="small">{MODE[c.mode]}</td>
                  <td className="small">
                    {Object.entries(c.counts).map(([k, v]) => <div key={k}>{LISTING_STATUS[k] || k}: {String(v)}</div>)}
                    {!Object.keys(c.counts).length && <span className="muted">—</span>}
                  </td>
                  <td className="small">{date(c.last_sync_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <h2>Son siparişler</h2>
          {d.recent_orders.length === 0 ? <p className="muted">Henüz sipariş yok.</p> : (
            <table>
              <thead><tr><th>Sipariş</th><th>Kanal</th><th>Durum</th><th className="num">Tutar</th></tr></thead>
              <tbody>
                {d.recent_orders.map((o: any) => (
                  <tr key={o.id}>
                    <td><Link href={`/siparisler?id=${o.id}`}>{o.external_id}</Link><div className="muted small">{date(o.ordered_at)}</div></td>
                    <td>{o.channel}</td>
                    <td><Badge value={o.status} label={ORDER_STATUS[o.status]} /> {o.oversold && <Badge value="critical" label="Stok yetersiz" />}</td>
                    <td className="num">{money(o.total_amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </>
  );
}
