const tl = new Intl.NumberFormat("tr-TR", { style: "currency", currency: "TRY", maximumFractionDigits: 2 });
const num = new Intl.NumberFormat("tr-TR");
const dt = new Intl.DateTimeFormat("tr-TR", { dateStyle: "short", timeStyle: "short", timeZone: "Europe/Istanbul" });

export const money = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : tl.format(Number(v)));
export const n = (v: unknown) => (v === null || v === undefined ? "—" : num.format(Number(v)));
export const date = (v: string | null | undefined) => (v ? dt.format(new Date(v)) : "—");

export const LISTING_STATUS: Record<string, string> = {
  draft: "Taslak",
  pending_publish: "Yayın bekliyor",
  active: "Satışta",
  paused: "Satışa kapalı",
  blocked: "Engelli (fiyat)",
  error: "Hata",
  removed: "Kaldırıldı",
};
export const ORDER_STATUS: Record<string, string> = {
  new: "Yeni",
  reserved: "Stok ayrıldı",
  forwarded: "E-Depo'ya iletildi",
  shipped: "Kargoda",
  delivered: "Teslim edildi",
  cancelled: "İptal",
  returned: "İade",
};
export const MODE: Record<string, string> = {
  api: "Resmî API (tam otomatik)",
  feed: "XML/CSV feed",
  manual: "Yarı otomatik (API yok)",
  sandbox: "Simülasyon (test)",
};
export const LEVEL: Record<string, string> = { info: "Bilgi", warning: "Uyarı", error: "Hata", critical: "Kritik" };
export const ACTION: Record<string, string> = {
  publish: "Yayınla",
  pause: "Satışa kapat",
  resume: "Satışa aç",
  price: "Fiyat",
  stock: "Stok",
  content: "İçerik",
  forward_order: "Siparişi ilet",
};
