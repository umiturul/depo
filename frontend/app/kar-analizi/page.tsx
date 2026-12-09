"use client";
import { useState } from "react";
import BarChart from "@/components/BarChart";
import { Notice, PageHeader, Stat } from "@/components/ui";
import { useData } from "@/components/useData";
import { money, n } from "@/lib/format";

const short = (v: number) => new Intl.NumberFormat("tr-TR", { notation: "compact", maximumFractionDigits: 1 }).format(v) + " ₺";

export default function Profit() {
  const [days, setDays] = useState(30);
  const [table, setTable] = useState(false);
  const { data: a, error } = useData(`/analytics?days=${days}`);
  const daily = (a?.daily || []).map((d: any) => ({ ...d, label: d.date.slice(8, 10) + "." + d.date.slice(5, 7) }));
  return (
    <>
      <PageHeader title="Kâr Analizi" desc={a?.note}
        actions={<select value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 30, 90, 180, 365].map((d) => <option key={d} value={d}>Son {d} gün</option>)}</select>} />
      {error && <Notice kind="bad">{error}</Notice>}
      {a && (
        <>
          <div className="grid grid-stats">
            <Stat label="Ciro" value={money(a.revenue)} />
            <Stat label="Tahmini net kâr" value={money(a.profit)} tone={Number(a.profit) < 0 ? "bad" : "good"} />
            <Stat label="Net kâr marjı" value={`%${a.margin_percent}`} />
            <Stat label="Sipariş" value={n(a.orders)} hint={`${a.cancelled_or_returned} iptal/iade`} />
          </div>
          <div className="row section" style={{ justifyContent: "flex-end" }}>
            <label className="check"><input type="checkbox" checked={table} onChange={(e) => setTable(e.target.checked)} /> Tablo görünümü</label>
          </div>
          {table ? (
            <div className="table-wrap">
              <table><thead><tr><th>Tarih</th><th className="num">Sipariş</th><th className="num">Ciro</th><th className="num">Net kâr</th></tr></thead>
                <tbody>{daily.map((d: any) => <tr key={d.date}><td>{d.date}</td><td className="num">{d.orders}</td><td className="num">{money(d.revenue)}</td><td className="num">{money(d.profit)}</td></tr>)}</tbody></table>
            </div>
          ) : (
            <div className="grid grid-2">
              <div className="card"><h2>Günlük ciro</h2>
                <BarChart title="Günlük ciro" format={short} data={daily.map((d: any) => ({ label: d.label, value: Number(d.revenue), detail: `${d.orders} sipariş` }))} /></div>
              <div className="card"><h2>Günlük tahmini net kâr</h2>
                <BarChart title="Günlük tahmini net kâr" format={short} data={daily.map((d: any) => ({ label: d.label, value: Number(d.profit) }))} /></div>
            </div>
          )}
          <div className="grid grid-2 section">
            <div className="card"><h2>Kanal bazında</h2>
              <table><thead><tr><th>Kanal</th><th className="num">Sipariş</th><th className="num">Ciro</th><th className="num">Komisyon</th><th className="num">Net kâr</th></tr></thead>
                <tbody>{a.by_channel.map((c: any) => <tr key={c.channel}><td>{c.channel}</td><td className="num">{c.orders}</td><td className="num">{money(c.revenue)}</td><td className="num">{money(c.commission)}</td><td className="num">{money(c.profit)}</td></tr>)}</tbody></table>
              {!a.by_channel.length && <p className="muted">Bu dönemde sipariş yok.</p>}
            </div>
            <div className="card"><h2>En kârlı ürünler</h2>
              <table><thead><tr><th>Ürün</th><th className="num">Adet</th><th className="num">Ciro</th><th className="num">Net kâr</th></tr></thead>
                <tbody>{a.top_products.map((p: any) => <tr key={p.name}><td>{p.name}</td><td className="num">{p.units}</td><td className="num">{money(p.revenue)}</td><td className="num">{money(p.profit)}</td></tr>)}</tbody></table>
              {!a.top_products.length && <p className="muted">Bu dönemde satış yok.</p>}
            </div>
          </div>
        </>
      )}
    </>
  );
}
