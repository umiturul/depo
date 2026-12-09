"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";
import { api } from "@/lib/api";

const NAV = [
  { href: "/", label: "Genel Bakış", icon: "◎" },
  { href: "/urunler", label: "Ürün Yönetimi", icon: "▦" },
  { href: "/stok", label: "Stok Yönetimi", icon: "▤" },
  { href: "/fiyat", label: "Fiyat Yönetimi", icon: "₺" },
  { href: "/siparisler", label: "Sipariş Yönetimi", icon: "◫" },
  { href: "/islemler", label: "Dolap İşlem Kuyruğu", icon: "✓" },
  { href: "/kanallar", label: "Kanal Yönetimi", icon: "⇄" },
  { href: "/senkronizasyon", label: "Senkronizasyon Geçmişi", icon: "↻" },
  { href: "/uyarilar", label: "Hata ve Uyarılar", icon: "!" },
  { href: "/kar-analizi", label: "Kâr Analizi", icon: "↗" },
  { href: "/ayarlar", label: "Sistem Ayarları", icon: "⚙" },
];

export type Me = { id: number; email: string; full_name: string; role: "admin" | "operator" | "viewer" };

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [open, setOpen] = useState(false);
  const [badges, setBadges] = useState<{ tasks: number; alerts: number }>({ tasks: 0, alerts: 0 });
  const isLogin = path.startsWith("/giris");

  useEffect(() => {
    if (isLogin) return;
    api<Me>("/auth/me").then(setMe).catch(() => {});
    const load = () =>
      api("/dashboard")
        .then((d) => setBadges({ tasks: d.urgent_tasks, alerts: d.open_alerts }))
        .catch(() => {});
    load();
    const t = setInterval(load, 60_000);
    return () => clearInterval(t);
  }, [isLogin, path]);

  useEffect(() => setOpen(false), [path]);

  if (isLogin) return <>{children}</>;

  async function logout() {
    await api("/auth/logout", { method: "POST" });
    router.push("/giris");
  }

  return (
    <div className="shell">
      <header className="topbar">
        <button className="btn ghost menu-btn" onClick={() => setOpen(!open)} aria-label="Menü">☰</button>
        <span className="brand">Moda Yakamoz × Dolap</span>
        <span className="spacer" />
        {me && (
          <span className="muted small">
            {me.email} · {me.role === "admin" ? "Yönetici" : me.role === "operator" ? "Operatör" : "İzleyici"}
          </span>
        )}
        <button className="btn ghost" onClick={logout}>Çıkış</button>
      </header>
      <nav className={`sidebar ${open ? "open" : ""}`} aria-label="Ana menü">
        {NAV.map((n) => {
          const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
          const count = n.href === "/islemler" ? badges.tasks : n.href === "/uyarilar" ? badges.alerts : 0;
          return (
            <Link key={n.href} href={n.href} className={active ? "active" : ""}>
              <span className="nav-icon" aria-hidden>{n.icon}</span>
              <span>{n.label}</span>
              {count > 0 && <span className="nav-count" aria-label={`${count} bekleyen`}>{count}</span>}
            </Link>
          );
        })}
      </nav>
      <main className="content">{children}</main>
    </div>
  );
}
