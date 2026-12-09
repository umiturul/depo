"use client";
import { useEffect, useState } from "react";
import { Badge, Empty, Notice, PageHeader, Pager } from "@/components/ui";
import { useData } from "@/components/useData";
import { api } from "@/lib/api";
import { date, LISTING_STATUS, MODE, money } from "@/lib/format";

export default function Channels() {
  const { data, reload, error } = useData("/channels");
  const [sel, setSel] = useState<number | null>(null);
  useEffect(() => { if (data && sel === null) setSel(data.channels[0]?.id ?? null); }, [data, sel]);
  const ch = data?.channels.find((c: any) => c.id === sel);
  return (
    <>
      <PageHeader title="Kanal Yönetimi" desc="Kaynak (E-Depo) ve satış kanallarının bağlantı yöntemi, erişim bilgileri ve ilanları." />
      {error && <Notice kind="bad">{error}</Notice>}
      <div className="tabs">
        {data?.channels.map((c: any) => <button key={c.id} className={c.id === sel ? "active" : ""} onClick={() => setSel(c.id)}>{c.name}</button>)}
      </div>
      {ch && (ch.kind === "source" ? <SourceChannel ch={ch} presets={data.feed_presets} reload={reload} /> : <SalesChannel ch={ch} reload={reload} />)}
      <div className="card section">
        <h2>Planlanan kanallar</h2>
        <p className="muted">Altyapı çoklu kanala hazırdır: her kanal bir bağlayıcı (adapter) olarak eklenir; stok rezervasyonu ve fiyat motoru tüm kanallarda ortaktır.</p>
        <table><thead><tr><th>Kanal</th><th>Resmî entegrasyon yolu</th></tr></thead>
          <tbody>{data?.planned.map((p: any) => <tr key={p.code}><td>{p.name}</td><td>{p.integration}</td></tr>)}</tbody></table>
      </div>
    </>
  );
}

function ChannelHead({ ch, reload }: { ch: any; reload: () => void }) {
  const [msg, setMsg] = useState<any>(null);
  async function patch(body: any) {
    try { await api(`/channels/${ch.id}`, { method: "PATCH", json: body }); reload(); } catch (e: any) { setMsg({ ok: false, message: e.message }); }
  }
  async function test() {
    setMsg({ ok: true, message: "Test ediliyor…" });
    setMsg(await api(`/channels/${ch.id}/test`, { method: "POST" }));
  }
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div><h2 style={{ margin: 0 }}>{ch.name}</h2><span className="muted">{MODE[ch.mode]} · Son senkronizasyon {date(ch.last_sync_at)}</span></div>
        <div className="row">
          <label className="check"><input type="checkbox" checked={ch.is_active} onChange={(e) => patch({ is_active: e.target.checked })} /> Aktif</label>
          {ch.kind === "sales" && <label className="check"><input type="checkbox" checked={ch.auto_publish} onChange={(e) => patch({ auto_publish: e.target.checked })} /> Yeni ürünleri otomatik yayın kuyruğuna al</label>}
          <button className="btn" onClick={test}>Bağlantıyı test et</button>
        </div>
      </div>
      <Notice kind={ch.mode === "manual" ? "warn" : ch.mode === "sandbox" ? "info" : "good"}>{ch.description}</Notice>
      {msg && <Notice kind={msg.ok ? "good" : "bad"}>{msg.message}
        {msg.sample && <pre className="small" style={{ whiteSpace: "pre-wrap", maxHeight: 240, overflow: "auto" }}>{JSON.stringify(msg.sample, null, 2)}</pre>}</Notice>}
    </div>
  );
}

function SourceChannel({ ch, presets, reload }: { ch: any; presets: any; reload: () => void }) {
  const [url, setUrl] = useState("");
  const [mapping, setMapping] = useState(JSON.stringify(ch.config?.mapping || presets[ch.config?.preset || "nested_tr"], null, 2));
  const [msg, setMsg] = useState<any>(null);
  async function saveUrl() {
    try { await api(`/channels/${ch.id}/credentials`, { method: "PUT", json: { key: "feed_url", value: url } }); setUrl(""); setMsg({ ok: true, t: "Feed adresi şifrelenerek kaydedildi." }); reload(); }
    catch (e: any) { setMsg({ ok: false, t: e.message }); }
  }
  async function saveMapping(preset?: string) {
    try {
      const body = preset ? { preset, mapping: null } : { mapping: JSON.parse(mapping) };
      await api(`/channels/${ch.id}`, { method: "PATCH", json: { config: body } });
      if (preset) setMapping(JSON.stringify(presets[preset], null, 2));
      setMsg({ ok: true, t: "Eşleme kaydedildi. 'Bağlantıyı test et' ile örnek ürünleri kontrol edin." }); reload();
    } catch (e: any) { setMsg({ ok: false, t: e.message.includes("JSON") ? "Geçersiz JSON" : e.message }); }
  }
  async function upload(f: File) {
    const fd = new FormData(); fd.append("file", f);
    try { await api(`/channels/${ch.id}/feed-upload`, { method: "POST", body: fd }); setMsg({ ok: true, t: "Dosya yüklendi." }); reload(); }
    catch (e: any) { setMsg({ ok: false, t: e.message }); }
  }
  async function sync() { await api("/sync/run", { method: "POST", json: { job: "catalog" } }); setMsg({ ok: true, t: "Senkronizasyon başlatıldı. Sonucu Senkronizasyon Geçmişi'nde görebilirsiniz." }); }
  return (
    <>
      <ChannelHead ch={ch} reload={reload} />
      <div className="grid grid-2 section">
        <div className="card">
          <h2>1. Feed kaynağı</h2>
          <p className="muted small">Moda Yakamoz XML bayilik paketinizle verilen ürün feed adresini girin. Adres token içerebileceği için şifrelenerek saklanır ve bir daha gösterilmez.</p>
          <p className="small">Durum: {ch.credentials_set.includes("feed_url") ? <Badge value="active" label="Feed adresi tanımlı" /> : ch.config?.feed_path ? <Badge value="info" label={`Yüklenen dosya kullanılıyor`} /> : <Badge value="warning" label="Tanımlı değil" />}</p>
          <div className="row"><input type="url" placeholder="https://…/xml?token=…" value={url} onChange={(e) => setUrl(e.target.value)} style={{ flex: 1 }} /><button className="btn primary" onClick={saveUrl} disabled={!url}>Kaydet</button></div>
          {ch.credentials_set.includes("feed_url") && <button className="btn danger sm section" onClick={async () => { await api(`/channels/${ch.id}/credentials/feed_url`, { method: "DELETE" }); reload(); }}>Feed adresini sil</button>}
          <p className="muted small section">Feed adresi yoksa E-Depo'dan indirdiğiniz XML/CSV dışa aktarımını yükleyin:</p>
          <input type="file" accept=".xml,.csv" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          <div className="row section"><button className="btn primary" onClick={sync}>Şimdi senkronize et</button></div>
        </div>
        <div className="card">
          <h2>2. Alan eşlemesi</h2>
          <p className="muted small">Feed'deki alanların (ürün, varyant, beden, renk, stok, alış fiyatı, fotoğraf) hangi XML etiketinde olduğunu tanımlar. Hazır şablon seçin, test edin; gerekirse düzenleyin.</p>
          <div className="row">{Object.keys(presets).map((k) => <button key={k} className={`btn sm ${ch.config?.preset === k && !ch.config?.mapping ? "primary" : ""}`} onClick={() => saveMapping(k)}>{k}</button>)}</div>
          <textarea className="mono section" style={{ minHeight: 260 }} value={mapping} onChange={(e) => setMapping(e.target.value)} />
          <button className="btn" onClick={() => saveMapping()}>Özel eşlemeyi kaydet</button>
        </div>
      </div>
      {msg && <Notice kind={msg.ok ? "good" : "bad"}>{msg.t}</Notice>}
    </>
  );
}

function SalesChannel({ ch, reload }: { ch: any; reload: () => void }) {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [cfg, setCfg] = useState<any>(ch.config || {});
  const [selected, setSelected] = useState<number[]>([]);
  const [msg, setMsg] = useState("");
  const { data, reload: reloadL } = useData(`/listings?channel_id=${ch.id}&status=${status}&page=${page}`);
  useEffect(() => setCfg(ch.config || {}), [ch]);
  async function saveCfg() {
    const c = { ...cfg };
    for (const k of ["title_max_length", "max_listed_stock", "stock_buffer", "description_max_length"]) c[k] = c[k] === "" || c[k] == null ? null : Number(c[k]);
    await api(`/channels/${ch.id}`, { method: "PATCH", json: { config: c } }); setMsg("Kanal ayarları kaydedildi."); reload();
  }
  async function publish(all: boolean) {
    const r = await api(`/channels/${ch.id}/publish`, { method: "POST", json: { all_drafts: all, listing_ids: selected } });
    await api("/sync/run", { method: "POST", json: { job: "listings" } });
    setMsg(`${r.queued} ilan yayın kuyruğuna alındı.${ch.mode === "manual" ? " Dolap İşlem Kuyruğu'nda yayın görevleri oluşturuldu." : ""}`);
    setSelected([]); setTimeout(reloadL, 800);
  }
  async function hold(id: number, h: boolean) { await api(`/listings/${id}/hold`, { method: "POST", json: { hold: h } }); reloadL(); }
  return (
    <>
      <ChannelHead ch={ch} reload={reload} />
      <div className="card section">
        <h2>İlan içeriği ve stok kuralları</h2>
        <div className="form-grid">
          <label className="field">Başlık şablonu<input value={cfg.title_template ?? "{brand} {name} {color} {size} Beden"} onChange={(e) => setCfg({ ...cfg, title_template: e.target.value })} /></label>
          <label className="field">Başlık en fazla (karakter)<input type="number" value={cfg.title_max_length ?? 60} onChange={(e) => setCfg({ ...cfg, title_max_length: e.target.value })} /></label>
          <label className="field">Kanala gösterilecek en fazla stok<input type="number" placeholder="sınırsız" value={cfg.max_listed_stock ?? ""} onChange={(e) => setCfg({ ...cfg, max_listed_stock: e.target.value })} /></label>
          <label className="field">Kanal stok tamponu<input type="number" value={cfg.stock_buffer ?? 0} onChange={(e) => setCfg({ ...cfg, stock_buffer: e.target.value })} /></label>
        </div>
        <label className="field section">Açıklama alt notu<textarea value={cfg.description_footer ?? ""} placeholder="Ürün yeni ve etiketlidir…" onChange={(e) => setCfg({ ...cfg, description_footer: e.target.value })} /></label>
        <p className="muted small">Açıklamalardan link, e-posta ve telefon numaraları otomatik temizlenir (pazaryeri dışına yönlendirme yasağı).</p>
        <button className="btn primary" onClick={saveCfg}>Kaydet</button>
      </div>
      <div className="section">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div className="tabs" style={{ marginBottom: 0, border: "none" }}>
            {["", "draft", "pending_publish", "active", "paused", "blocked", "error"].map((s) => (
              <button key={s} className={status === s ? "active" : ""} onClick={() => { setStatus(s); setPage(1); }}>
                {s ? LISTING_STATUS[s] : "Tümü"} {s && data?.counts?.[s] ? `(${data.counts[s]})` : ""}
              </button>
            ))}
          </div>
          <div className="row">
            <button className="btn" disabled={!selected.length} onClick={() => publish(false)}>Seçilenleri yayınla ({selected.length})</button>
            <button className="btn primary" disabled={!data?.counts?.draft} onClick={() => publish(true)}>Tüm taslakları yayınla</button>
          </div>
        </div>
        {msg && <Notice kind="good">{msg}</Notice>}
        <div className="table-wrap section">
          <table>
            <thead><tr><th></th><th>Ürün</th><th>SKU</th><th>Durum</th><th className="num">Fiyat (hedef / kanalda)</th><th className="num">Stok (hedef / kanalda)</th><th>Kanal ilan no</th><th></th></tr></thead>
            <tbody>
              {data?.items.map((l: any) => (
                <tr key={l.id}>
                  <td>{l.status === "draft" && <input type="checkbox" aria-label="Seç" checked={selected.includes(l.id)} onChange={(e) => setSelected(e.target.checked ? [...selected, l.id] : selected.filter((x) => x !== l.id))} />}</td>
                  <td>{l.title}<div className="muted small">{l.product_name}</div></td>
                  <td className="mono">{l.sku}</td>
                  <td><Badge value={l.status} label={LISTING_STATUS[l.status]} />{l.manual_hold && <> <Badge value="skipped" label="Elle durduruldu" /></>}{l.out_of_sync_since && <div className="muted small">Bekleyen değişiklik: {date(l.out_of_sync_since)}</div>}{l.last_error && <div className="error-text small">{l.last_error}</div>}</td>
                  <td className="num">{money(l.desired_price)} / {money(l.published_price)}</td>
                  <td className="num">{l.desired_stock} / {l.published_stock ?? "—"}</td>
                  <td className="mono">{l.external_id || "—"}</td>
                  <td><button className="btn sm" onClick={() => hold(l.id, !l.manual_hold)}>{l.manual_hold ? "Serbest bırak" : "Durdur"}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {data && !data.items.length && <Empty>İlan yok. Ürünler E-Depo'dan senkronize edildikten sonra taslak ilanlar burada oluşur.</Empty>}
        </div>
        {data && <Pager page={page} total={data.total} size={100} onPage={setPage} />}
      </div>
    </>
  );
}
