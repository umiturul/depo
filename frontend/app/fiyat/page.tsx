"use client";
import { useEffect, useState } from "react";
import { Badge, Notice, PageHeader, Pager } from "@/components/ui";
import { useData } from "@/components/useData";
import { api } from "@/lib/api";
import { money } from "@/lib/format";

const FIELDS: [string, string, string][] = [
  ["margin_percent", "Kâr marjı (alışa göre %)", "%"],
  ["min_profit_amount", "Minimum kâr (TL)", "TL"],
  ["commission_percent", "Kanal komisyonu (%)", "%"],
  ["tax_percent", "Vergi/stopaj payı (%)", "%"],
  ["fixed_fee", "Sabit hizmet bedeli (TL)", "TL"],
  ["shipping_cost", "Kargo maliyeti (TL)", "TL"],
  ["packaging_cost", "Paketleme (TL)", "TL"],
  ["extra_cost", "Diğer maliyet (TL)", "TL"],
  ["min_price", "Minimum satış fiyatı (TL)", "TL"],
];

export default function Pricing() {
  const { data: rules, reload } = useData<any[]>("/pricing/rules");
  const [sel, setSel] = useState<string>("");
  const [form, setForm] = useState<any>({});
  const [msg, setMsg] = useState<{ kind: "good" | "bad"; text: string } | null>(null);
  const [preview, setPreview] = useState<any>(null);
  const [cost, setCost] = useState("250");
  const [onlyBlocked, setOnlyBlocked] = useState(false);
  const [page, setPage] = useState(1);
  const rule = rules?.find((r) => String(r.channel_id ?? "default") === sel);

  useEffect(() => { if (rules && !sel) setSel(String(rules[1]?.channel_id ?? "default")); }, [rules, sel]);
  useEffect(() => {
    if (rule) setForm(Object.fromEntries([...FIELDS.map(([k]) => [k, rule[k] ?? ""]), ["rounding", rule.rounding ?? "x9.90"]]));
  }, [rule]);

  const body = () => {
    const b: any = { rounding: form.rounding };
    for (const [k] of FIELDS) {
      const v = String(form[k] ?? "").replace(",", ".").trim();
      b[k] = v === "" ? (k === "min_price" ? null : 0) : v;
    }
    return b;
  };
  useEffect(() => {
    if (!form.rounding) return;
    const t = setTimeout(() => {
      api("/pricing/preview", { method: "POST", json: { cost: cost.replace(",", ".") || "0", rule: body() } }).then(setPreview).catch(() => setPreview(null));
    }, 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [form, cost]);

  async function save() {
    try {
      await api(`/pricing/rules/${sel}`, { method: "PUT", json: body() });
      setMsg({ kind: "good", text: "Kural kaydedildi. Fiyatlar bir sonraki senkronizasyonda güncellenir." });
      reload();
    } catch (e: any) {
      setMsg({ kind: "bad", text: e.message });
    }
  }

  const channelId = sel !== "default" ? sel : null;
  const { data: variants } = useData(channelId ? `/pricing/variants?channel_id=${channelId}&only_blocked=${onlyBlocked}&page=${page}` : null, [rules]);

  return (
    <>
      <PageHeader title="Fiyat Yönetimi" desc="Satış fiyatı = (alış + hedef kâr + kargo + paketleme + sabit ücret) ÷ (1 − komisyon − vergi payı). Sonuç yalnızca yukarı yuvarlanır; başabaşın altındaki her fiyat engellenir." />
      <div className="tabs">
        {rules?.map((r) => (
          <button key={String(r.channel_id)} className={String(r.channel_id ?? "default") === sel ? "active" : ""} onClick={() => setSel(String(r.channel_id ?? "default"))}>{r.channel}</button>
        ))}
      </div>
      {sel !== "default" && rule && Number(rule.commission_percent || 0) === 0 && (
        <Notice kind="warn">Bu kanal için komisyon %0 görünüyor. Dolap'ın güncel komisyon ve hizmet bedellerini satıcı hesabınızdan kontrol edip buraya girin; aksi halde kâr olduğundan yüksek hesaplanır.</Notice>
      )}
      <div className="grid grid-2">
        <div className="card">
          <h2>Kural</h2>
          <div className="form-grid">
            {FIELDS.map(([k, label]) => (
              <label key={k} className="field">{label}
                <input inputMode="decimal" value={form[k] ?? ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
              </label>
            ))}
            <label className="field">Yuvarlama
              <select value={form.rounding || "x9.90"} onChange={(e) => setForm({ ...form, rounding: e.target.value })}>
                <option value="x9.90">…9,90</option><option value="x9.99">…9,99</option><option value="integer">Tam sayı</option><option value="none">Yok</option>
              </select>
            </label>
          </div>
          <div className="row section"><button className="btn primary" onClick={save}>Kaydet</button></div>
          {msg && <Notice kind={msg.kind}>{msg.text}</Notice>}
        </div>
        <div className="card">
          <h2>Hesap önizleme</h2>
          <label className="field">Örnek alış fiyatı (TL)<input inputMode="decimal" value={cost} onChange={(e) => setCost(e.target.value)} /></label>
          {preview && (
            <table className="section">
              <tbody>
                <tr><td>Satış fiyatı</td><td className="num"><strong>{money(preview.price)}</strong></td></tr>
                <tr><td>Başabaş fiyatı</td><td className="num">{money(preview.breakeven)}</td></tr>
                <tr><td>Komisyon</td><td className="num">{money(preview.commission_amount)}</td></tr>
                <tr><td>Net kâr</td><td className="num">{money(preview.net_profit)}</td></tr>
                <tr><td>Alışa göre marj</td><td className="num">%{preview.margin_on_cost_percent ?? "—"}</td></tr>
                <tr><td>Durum</td><td className="num">{preview.blocked ? <Badge value="error" label={preview.reason} /> : <Badge value="active" label="Satışa uygun" />}</td></tr>
              </tbody>
            </table>
          )}
        </div>
      </div>
      {channelId && (
        <div className="section">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>Varyant fiyatları</h2>
            <label className="check"><input type="checkbox" checked={onlyBlocked} onChange={(e) => { setOnlyBlocked(e.target.checked); setPage(1); }} /> Yalnızca engellenenler</label>
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Ürün</th><th>SKU</th><th className="num">Alış</th><th className="num">Hesaplanan</th><th className="num">Kanalda</th><th className="num">Başabaş</th><th className="num">Net kâr</th><th>Kaynak</th><th>Durum</th></tr></thead>
              <tbody>
                {variants?.items.map((v: any) => (
                  <tr key={v.variant_id} className={v.blocked ? "issue" : ""}>
                    <td>{v.name}<div className="muted small">{v.color} / {v.size}</div></td>
                    <td className="mono">{v.sku}</td>
                    <td className="num">{money(v.cost_price)}</td>
                    <td className="num"><strong>{money(v.price)}</strong></td>
                    <td className="num">{money(v.published_price)}</td>
                    <td className="num">{money(v.breakeven)}</td>
                    <td className="num">{money(v.net_profit)}</td>
                    <td className="small">{v.source === "manual" ? "Sabit" : v.source === "floor" ? "Taban" : "Kural"}</td>
                    <td>{v.blocked ? <Badge value="error" label={v.reason} /> : <Badge value="active" label="Uygun" />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {variants && <Pager page={page} total={variants.total} size={100} onPage={setPage} />}
        </div>
      )}
    </>
  );
}
