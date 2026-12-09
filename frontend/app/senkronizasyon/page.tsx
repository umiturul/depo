"use client";
import { useState } from "react";
import { Badge, Empty, Notice, PageHeader } from "@/components/ui";
import { useData } from "@/components/useData";
import { api } from "@/lib/api";
import { date } from "@/lib/format";

const JOBS: Record<string, string> = { catalog: "E-Depo katalog", listings: "İlan / stok / fiyat", orders: "Sipariş çekme", health: "Sağlık kontrolü" };
const STATUS: Record<string, string> = { success: "Başarılı", partial: "Kısmi", failed: "Başarısız", running: "Çalışıyor", skipped: "Atlandı" };
const STAT_LABELS: Record<string, string> = {
  products_seen: "ürün okundu", created: "yeni", updated: "güncellendi", variants_created: "yeni varyant", stock_changed: "stok değişti",
  cost_changed: "alış fiyatı değişti", deactivated: "pasife alındı", skipped: "atlandı", reservations_consumed: "rezerv kapandı",
  evaluated: "incelendi", published: "yayın", price_updates: "fiyat", stock_updates: "stok", paused: "kapatıldı", resumed: "açıldı",
  content_updates: "içerik", deferred: "manuel göreve", blocked: "fiyat engeli", errors: "hata", fetched: "çekildi", new: "yeni",
};

export default function SyncHistory() {
  const [job, setJob] = useState("");
  const { data, error, reload } = useData<any[]>(`/sync/runs?job=${job}`);
  const [msg, setMsg] = useState("");
  async function run(j: string) {
    try { await api("/sync/run", { method: "POST", json: { job: j } }); setMsg(`${JOBS[j]} başlatıldı.`); setTimeout(reload, 1500); }
    catch (e: any) { setMsg(e.message); }
  }
  return (
    <>
      <PageHeader title="Senkronizasyon Geçmişi" desc="Zamanlanmış işler: E-Depo kataloğu 15 dk, ilan/stok/fiyat 5 dk, sipariş 5 dk, sağlık kontrolü 5 dk'da bir çalışır (ayarlanabilir). Çakışan çalışmalar veritabanı kilidiyle engellenir."
        actions={<>{Object.entries(JOBS).map(([k, v]) => <button key={k} className="btn" onClick={() => run(k)}>{v} çalıştır</button>)}</>} />
      {msg && <Notice kind="info">{msg}</Notice>}
      {error && <Notice kind="bad">{error}</Notice>}
      <div className="row"><select value={job} onChange={(e) => setJob(e.target.value)}><option value="">Tüm işler</option>{Object.entries(JOBS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select><button className="btn" onClick={reload}>Yenile</button></div>
      <div className="table-wrap section">
        <table>
          <thead><tr><th>Başlangıç</th><th>İş</th><th>Kanal</th><th>Durum</th><th>Sonuç</th><th>Süre</th></tr></thead>
          <tbody>
            {data?.map((r) => (
              <tr key={r.id}>
                <td className="small">{date(r.started_at)}</td>
                <td>{JOBS[r.job] || r.job}</td>
                <td>{r.channel}</td>
                <td><Badge value={r.status} label={STATUS[r.status] || r.status} /></td>
                <td className="small">
                  {Object.entries(r.stats || {}).filter(([, v]) => Number(v) > 0).map(([k, v]) => `${v} ${STAT_LABELS[k] || k}`).join(" · ") || "değişiklik yok"}
                  {r.error && <div className="error-text">{r.error}</div>}
                </td>
                <td className="small">{r.finished_at ? `${((new Date(r.finished_at).getTime() - new Date(r.started_at).getTime()) / 1000).toFixed(1)} sn` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.length && <Empty>Henüz senkronizasyon çalışmadı.</Empty>}
      </div>
    </>
  );
}
