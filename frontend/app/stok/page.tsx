"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Badge, Empty, Notice, PageHeader, Pager } from "@/components/ui";
import { useData } from "@/components/useData";
import { date, LISTING_STATUS } from "@/lib/format";

function StockInner() {
  const sp = useSearchParams();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [issues, setIssues] = useState(sp.get("sorunlu") === "1");
  const [page, setPage] = useState(1);
  const { data, error } = useData(`/stock?q=${encodeURIComponent(query)}&only_issues=${issues}&page=${page}&page_size=100`);
  return (
    <>
      <PageHeader title="Stok Yönetimi"
        desc={<>Satılabilir stok = E-Depo stoğu − aktif rezervasyonlar − güvenlik payı ({data?.safety_buffer ?? "…"} adet). Siparişler anında rezerve edilir ve tüm kanallara yansıtılır.</>} />
      <form className="row" onSubmit={(e) => { e.preventDefault(); setPage(1); setQuery(q); }}>
        <input placeholder="SKU, barkod veya ürün adı" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: 1, minWidth: 220 }} />
        <label className="check"><input type="checkbox" checked={issues} onChange={(e) => { setIssues(e.target.checked); setPage(1); }} /> Yalnızca uyuşmazlıklar</label>
        <button className="btn">Ara</button>
      </form>
      {error && <Notice kind="bad">{error}</Notice>}
      <div className="table-wrap section">
        <table>
          <thead>
            <tr><th>Ürün</th><th>SKU</th><th>Renk / Beden</th><th className="num">E-Depo</th><th className="num">Rezerv</th><th className="num">Satılabilir</th>
              {data?.channels.map((c: string) => <th key={c}>{c.charAt(0).toUpperCase() + c.slice(1)}: kanalda / olması gereken</th>)}<th>Stok zamanı</th></tr>
          </thead>
          <tbody>
            {data?.items.map((r: any) => (
              <tr key={r.variant_id} className={r.issue ? "issue" : ""}>
                <td>{r.name}</td>
                <td className="mono">{r.sku}</td>
                <td>{r.color} / {r.size}</td>
                <td className="num">{r.source_stock}</td>
                <td className="num">{r.reserved}</td>
                <td className="num"><strong>{r.sellable}</strong></td>
                {data.channels.map((c: string) => {
                  const x = r.channels[c];
                  return (
                    <td key={c} className="small">
                      {x.status ? <Badge value={x.status} label={LISTING_STATUS[x.status]} /> : <span className="muted">ilan yok</span>}{" "}
                      {x.published ?? "—"} / {x.expected} {x.mismatch && <Badge value="warning" label="Uyuşmuyor" />}
                    </td>
                  );
                })}
                <td className="small">{date(r.stock_updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.items.length && <Empty>{issues ? "Uyuşmazlık yok 👍" : "Kayıt yok."}</Empty>}
      </div>
      {data && <Pager page={page} total={data.total} size={100} onPage={setPage} />}
    </>
  );
}

export default function Stock() {
  return <Suspense><StockInner /></Suspense>;
}
