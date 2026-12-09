"use client";
import { useState } from "react";
import { Badge, Empty, Notice, PageHeader } from "@/components/ui";
import { useData } from "@/components/useData";
import { api } from "@/lib/api";
import { ACTION, date, money } from "@/lib/format";

const PRIORITY: Record<number, [string, string]> = {
  1: ["critical", "Acil"], 2: ["error", "Yüksek"], 3: ["warning", "Normal"], 5: ["info", "Düşük"], 6: ["skipped", "Düşük"],
};

function Copy({ text, label }: { text: string; label: string }) {
  const [ok, setOk] = useState(false);
  return (
    <div className="copy-box">
      <pre aria-label={label}>{text}</pre>
      <button className="btn sm" onClick={async () => { await navigator.clipboard.writeText(text); setOk(true); setTimeout(() => setOk(false), 1500); }}>
        {ok ? "Kopyalandı ✓" : "Kopyala"}
      </button>
    </div>
  );
}

export default function Tasks() {
  const [status, setStatus] = useState("open");
  const [action, setAction] = useState("");
  const { data, error, reload } = useData(`/tasks?status=${status}&action=${action}`);
  const [ext, setExt] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState<Record<number, string>>({});

  async function complete(id: number) {
    try {
      await api(`/tasks/${id}/complete`, { method: "POST", json: { external_id: ext[id] || null } });
      reload();
    } catch (e: any) { setMsg({ ...msg, [id]: e.message }); }
  }
  async function dismiss(id: number) {
    if (!confirm("Görev yok sayılsın mı? Kanal durumu değişmez; sonraki senkronizasyonda gerekirse yeniden oluşur.")) return;
    await api(`/tasks/${id}/dismiss`, { method: "POST" });
    reload();
  }

  return (
    <>
      <PageHeader title="Dolap İşlem Kuyruğu"
        desc="Dolap'ın satıcılara açık resmî API'si olmadığı için bu işlemler Dolap uygulamasında sizin tarafınızdan yapılır. Sistem her şeyi hazırlar, önceliklendirir ve tek tıkla onaylatır. Her ilan için yalnızca bir güncel görev tutulur." />
      <div className="row">
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="open">Bekleyen</option><option value="done">Tamamlanan</option><option value="superseded">Gereksizleşen</option><option value="dismissed">Yok sayılan</option>
        </select>
        <select value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">Tüm işlemler</option>
          {Object.entries(ACTION).map(([k, v]) => <option key={k} value={k}>{v} {data?.counts?.[k] ? `(${data.counts[k]})` : ""}</option>)}
        </select>
        <button className="btn" onClick={reload}>Yenile</button>
      </div>
      {error && <Notice kind="bad">{error}</Notice>}
      <div className="grid section">
        {data?.items.map((t: any) => {
          const p = t.payload || {};
          const [tone, plabel] = PRIORITY[t.priority] || ["info", "Normal"];
          const isForward = t.action === "forward_order";
          const needsId = (p.changes || []).includes("publish") && !p.external_id;
          return (
            <div className="card" key={t.id}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div className="row"><Badge value={tone} label={plabel} /> <strong>{t.title}</strong></div>
                <span className="muted small">{date(t.created_at)}</span>
              </div>
              {isForward ? (
                <div className="section">
                  <p className="muted">Siparişi Moda Yakamoz bayi panelinden (E-Depo) oluşturun / iletin. Tamamlandığında sipariş "E-Depo'ya iletildi" olur.</p>
                  <Copy label="Sipariş" text={[...(p.lines || []), "", `Alıcı: ${p.customer || "-"}`, `Adres: ${p.address || "-"}`].join("\n")} />
                </div>
              ) : (
                <div className="grid grid-2 section">
                  <div>
                    <div className="row small">
                      {(p.changes || []).map((c: string) => <Badge key={c} value={c === "pause" ? "critical" : "info"} label={ACTION[c] || c} />)}
                      {p.external_id && <span className="muted">Dolap ilan: <span className="mono">{p.external_id}</span></span>}
                    </div>
                    <table className="section"><tbody>
                      <tr><td>Hedef durum</td><td>{p.active ? <Badge value="active" label="Satışta" /> : <Badge value="paused" label="Satışa kapalı" />}</td></tr>
                      <tr><td>Fiyat</td><td><strong>{money(p.price)}</strong></td></tr>
                      <tr><td>Stok</td><td><strong>{p.stock}</strong></td></tr>
                      <tr><td>Beden / Renk</td><td>{p.attributes?.size} / {p.attributes?.color}</td></tr>
                      <tr><td>Marka / Kategori</td><td>{p.attributes?.brand} · {p.attributes?.category}</td></tr>
                      <tr><td>Barkod / SKU</td><td className="mono">{p.attributes?.barcode} · {p.attributes?.sku}</td></tr>
                    </tbody></table>
                  </div>
                  <div>
                    {((p.changes || []).includes("publish") || (p.changes || []).includes("content")) && (
                      <>
                        <h3>Başlık</h3><Copy label="Başlık" text={p.title || ""} />
                        <h3 className="section">Açıklama</h3><Copy label="Açıklama" text={p.description || ""} />
                        <h3 className="section">Fotoğraflar</h3>
                        <div className="img-strip">{(p.images || []).map((u: string) => <a key={u} href={u} target="_blank" rel="noreferrer noopener" download><img src={u} alt="" referrerPolicy="no-referrer" /></a>)}</div>
                      </>
                    )}
                  </div>
                </div>
              )}
              {t.status === "open" && (
                <div className="row section">
                  {needsId && <input placeholder="Dolap ilan no / bağlantısı" value={ext[t.id] || ""} onChange={(e) => setExt({ ...ext, [t.id]: e.target.value })} style={{ minWidth: 240 }} />}
                  <button className="btn primary" onClick={() => complete(t.id)} disabled={needsId && !ext[t.id]}>{isForward ? "E-Depo'ya ilettim ✓" : "Dolap'ta yaptım ✓"}</button>
                  <button className="btn ghost" onClick={() => dismiss(t.id)}>Yok say</button>
                </div>
              )}
              {msg[t.id] && <Notice kind="bad">{msg[t.id]}</Notice>}
            </div>
          );
        })}
        {data && !data.items.length && <Empty>{status === "open" ? "Bekleyen işlem yok. Dolap ilanlarınız sistemle uyumlu." : "Kayıt yok."}</Empty>}
      </div>
    </>
  );
}
