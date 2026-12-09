"use client";
import { useState } from "react";
import { Badge, Empty, Notice, PageHeader } from "@/components/ui";
import { useData } from "@/components/useData";
import { api } from "@/lib/api";
import { date, LEVEL } from "@/lib/format";

const CATEGORY: Record<string, string> = {
  sync_error: "Senkronizasyon hatası", stock_mismatch: "Stok uyuşmazlığı", oversold: "Fazla satış", low_stock: "Düşük stok",
  price_blocked: "Fiyat engeli", feed_anomaly: "Feed anomalisi", manual_action: "Manuel işlem", order: "Sipariş", data_quality: "Veri kalitesi",
};

export default function Alerts() {
  const [resolved, setResolved] = useState(false);
  const [level, setLevel] = useState("");
  const { data, error, reload } = useData<any[]>(`/alerts?resolved=${resolved}&level=${level}`);
  async function resolve(id: number) { await api(`/alerts/${id}/resolve`, { method: "POST" }); reload(); }
  return (
    <>
      <PageHeader title="Hata ve Uyarılar" desc="Hata, kritik ve uyarı seviyesindeki kayıtlar tanımlıysa Telegram/Webhook ile bildirilir. Aynı sorun tekrarlandığında yeni kayıt açılmaz, sayacı artar; sorun giderildiğinde çoğu uyarı kendiliğinden kapanır." />
      <div className="row">
        <select value={String(resolved)} onChange={(e) => setResolved(e.target.value === "true")}><option value="false">Açık</option><option value="true">Çözülmüş</option></select>
        <select value={level} onChange={(e) => setLevel(e.target.value)}><option value="">Tüm seviyeler</option>{Object.entries(LEVEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
      </div>
      {error && <Notice kind="bad">{error}</Notice>}
      <div className="table-wrap section">
        <table>
          <thead><tr><th>Seviye</th><th>Tür</th><th>Mesaj</th><th className="num">Tekrar</th><th>Son görülme</th><th></th></tr></thead>
          <tbody>
            {data?.map((a) => (
              <tr key={a.id}>
                <td><Badge value={a.level} label={LEVEL[a.level]} /></td>
                <td className="small">{CATEGORY[a.category] || a.category}</td>
                <td>{a.message}</td>
                <td className="num">{a.occurrences}</td>
                <td className="small">{date(a.last_seen_at)}</td>
                <td>{!a.resolved_at && <button className="btn sm" onClick={() => resolve(a.id)}>Çözüldü</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.length && <Empty>{resolved ? "Kayıt yok." : "Açık uyarı yok."}</Empty>}
      </div>
    </>
  );
}
