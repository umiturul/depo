// Backend'e aynı köken (/api) üzerinden erişim. Oturum httpOnly çerezde tutulur.
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = opts;
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...(headers || {}) },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
    ...rest,
  });
  if (res.status === 401 && typeof window !== "undefined" && !location.pathname.startsWith("/giris")) {
    location.href = "/giris";
    throw new ApiError(401, "Oturum gerekli");
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const d = data?.detail;
    const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x: any) => x.msg).join(", ") : `Hata (${res.status})`;
    throw new ApiError(res.status, msg);
  }
  return data as T;
}
