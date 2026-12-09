"use client";
import { useEffect, useState } from "react";
import { Badge, Notice, PageHeader } from "@/components/ui";
import { useData } from "@/components/useData";
import { api } from "@/lib/api";
import { date } from "@/lib/format";

const SETTINGS: Record<string, [string, string]> = {
  safety_buffer: ["Güvenlik payı (adet)", "Moda Yakamoz stoğu diğer bayilerle ortaktır; feed yenilenene kadar başkası satabilir. Satılabilir stoktan bu kadar düşülür."],
  low_stock_pause_threshold: ["Satışa kapatma eşiği", "Kanala gidecek stok bu değer veya altındaysa ilan satışa kapatılır."],
  max_deactivation_ratio: ["Feed koruma oranı (0–1)", "Bir senkronizasyonda ürünlerin bu oranından fazlası kaybolursa feed bozuk sayılır, ürünler pasife alınmaz."],
  price_change_min_amount: ["Asgari fiyat değişimi (TL)", "Bu tutardan küçük fiyat farkları kanala gönderilmez."],
  manual_task_sla_minutes: ["Acil manuel işlem süresi (dk)", "Acil Dolap işlemi bu süreden uzun beklerse uyarı/bildirim üretilir."],
  max_listing_errors: ["Hata eşiği", "Bir ilan bu kadar ardışık hata alırsa hata durumuna geçer ve bildirim gönderilir."],
};

export default function SettingsPage() {
  const { data } = useData("/settings");
  const { data: me } = useData("/auth/me");
  const [vals, setVals] = useState<any>({});
  const [msg, setMsg] = useState<any>(null);
  useEffect(() => { if (data) setVals(data.values); }, [data]);
  const isAdmin = me?.role === "admin";
  async function save() {
    try {
      const body = Object.fromEntries(Object.keys(SETTINGS).map((k) => [k, Number(String(vals[k]).replace(",", "."))]));
      await api("/settings", { method: "PUT", json: body });
      setMsg({ ok: true, t: "Ayarlar kaydedildi." });
    } catch (e: any) { setMsg({ ok: false, t: e.message }); }
  }
  return (
    <>
      <PageHeader title="Sistem Ayarları" />
      <div className="card">
        <h2>Otomasyon kuralları</h2>
        <div className="grid grid-2">
          {Object.entries(SETTINGS).map(([k, [label, help]]) => (
            <label key={k} className="field">{label}
              <input inputMode="decimal" value={vals[k] ?? ""} disabled={!isAdmin} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />
              <span className="muted small">{help}</span>
            </label>
          ))}
        </div>
        {isAdmin && <button className="btn primary section" onClick={save}>Kaydet</button>}
        {msg && <Notice kind={msg.ok ? "good" : "bad"}>{msg.t}</Notice>}
      </div>
      <div className="card section">
        <h2>Bildirimler</h2>
        <p className="muted">Telegram botu ve/veya webhook sunucu ortam değişkenleriyle tanımlanır (APP_TELEGRAM_BOT_TOKEN, APP_TELEGRAM_CHAT_ID, APP_NOTIFY_WEBHOOK_URL). Gizli değerler panelde gösterilmez.</p>
      </div>
      {isAdmin && <Users />}
      {isAdmin && <Audit />}
    </>
  );
}

function Users() {
  const { data, reload } = useData<any[]>("/users");
  const [form, setForm] = useState({ email: "", full_name: "", password: "", role: "operator" });
  const [err, setErr] = useState("");
  async function create() {
    try { await api("/users", { method: "POST", json: form }); setForm({ email: "", full_name: "", password: "", role: "operator" }); setErr(""); reload(); }
    catch (e: any) { setErr(e.message); }
  }
  async function patch(id: number, body: any) {
    try { await api(`/users/${id}`, { method: "PATCH", json: body }); reload(); } catch (e: any) { setErr(e.message); }
  }
  return (
    <div className="card section">
      <h2>Kullanıcılar ve roller</h2>
      <p className="muted small">Yönetici: tüm ayarlar ve erişim bilgileri · Operatör: ürün, fiyat, sipariş, manuel işlemler · İzleyici: yalnızca görüntüleme</p>
      <table>
        <thead><tr><th>E-posta</th><th>Rol</th><th>Durum</th></tr></thead>
        <tbody>{data?.map((u) => (
          <tr key={u.id}>
            <td>{u.email}<div className="muted small">{u.full_name}</div></td>
            <td><select value={u.role} onChange={(e) => patch(u.id, { role: e.target.value })}><option value="admin">Yönetici</option><option value="operator">Operatör</option><option value="viewer">İzleyici</option></select></td>
            <td><button className="btn sm" onClick={() => patch(u.id, { is_active: !u.is_active })}>{u.is_active ? <Badge value="active" label="Aktif" /> : <Badge value="skipped" label="Pasif" />}</button></td>
          </tr>
        ))}</tbody>
      </table>
      <h3 className="section">Yeni kullanıcı</h3>
      <div className="form-grid">
        <input placeholder="E-posta" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        <input placeholder="Ad soyad" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
        <input placeholder="Parola (en az 10 karakter)" type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option value="operator">Operatör</option><option value="viewer">İzleyici</option><option value="admin">Yönetici</option></select>
      </div>
      <button className="btn primary section" onClick={create}>Ekle</button>
      {err && <Notice kind="bad">{err}</Notice>}
    </div>
  );
}

function Audit() {
  const { data } = useData<any[]>("/audit?limit=100");
  return (
    <div className="card section">
      <h2>İşlem kayıtları (son 100)</h2>
      <div className="table-wrap" style={{ maxHeight: 400, overflowY: "auto" }}>
        <table>
          <thead><tr><th>Zaman</th><th>Kullanıcı</th><th>İşlem</th><th>Kayıt</th><th>Ayrıntı</th></tr></thead>
          <tbody>{data?.map((a) => (
            <tr key={a.id}><td className="small">{date(a.created_at)}</td><td>{a.user_id ?? "—"}</td><td>{a.action}</td><td className="small">{a.entity} {a.entity_id}</td>
              <td className="mono" style={{ maxWidth: 360, overflow: "hidden", textOverflow: "ellipsis" }}>{JSON.stringify(a.details)}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}
