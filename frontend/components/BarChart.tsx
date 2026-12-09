"use client";
import { useState } from "react";

type Datum = { label: string; value: number; detail?: string };

/**
 * Tek serili sütun grafiği (zaman serisi büyüklüğü). Tek renk (series-1), lejant yok,
 * sütunlar arası 2px boşluk, taban çizgisine oturan 4px yuvarlatılmış uç, her sütunda
 * hover ipucu. Erişilebilirlik için aynı veri tablo görünümüyle de sunulur.
 */
export default function BarChart({ data, format, title }: { data: Datum[]; format: (v: number) => string; title: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 560, H = 220, L = 60, R = 8, T = 10, B = 26;
  const max = Math.max(0, ...data.map((d) => d.value));
  const min = Math.min(0, ...data.map((d) => d.value));
  const span = max - min || 1;
  const y = (v: number) => T + ((max - v) / span) * (H - T - B);
  const step = (W - L - R) / Math.max(1, data.length);
  const bw = Math.max(1, step - 2);
  const ticks = [max, (max + min) / 2, min].filter((v, i, a) => a.indexOf(v) === i);
  const labelEvery = Math.ceil(data.length / 8);

  return (
    <div className="viz" role="img" aria-label={title}>
      <svg viewBox={`0 0 ${W} ${H}`}>
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid-line" x1={L} x2={W - R} y1={y(t)} y2={y(t)} />
            <text className="axis-text" x={L - 6} y={y(t) + 4} textAnchor="end">{format(t)}</text>
          </g>
        ))}
        {data.map((d, i) => {
          const x = L + i * step + 1;
          const y0 = y(0), y1 = y(d.value);
          const top = Math.min(y0, y1), h = Math.max(Math.abs(y0 - y1), d.value === 0 ? 0 : 1);
          const r = Math.min(4, h, bw / 2);
          // Uç yuvarlak, taban düz: pozitifte üst köşeler, negatifte alt köşeler yuvarlanır
          const path = d.value >= 0
            ? `M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + bw - r} Q${x + bw},${top} ${x + bw},${top + r} V${top + h} Z`
            : `M${x},${top} V${top + h - r} Q${x},${top + h} ${x + r},${top + h} H${x + bw - r} Q${x + bw},${top + h} ${x + bw},${top + h - r} V${top} Z`;
          return (
            <g key={d.label}>
              {h > 0 && <path className={`bar ${d.value < 0 ? "bar-neg" : ""} ${hover === i ? "hover" : ""}`} d={path} />}
              <rect x={L + i * step} y={T} width={step} height={H - T - B} fill="transparent"
                onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} tabIndex={0}>
                <title>{`${d.label}: ${format(d.value)}`}</title>
              </rect>
              {i % labelEvery === 0 && <text className="axis-text" x={x + bw / 2} y={H - 8} textAnchor="middle">{d.label}</text>}
            </g>
          );
        })}
      </svg>
      {hover !== null && (
        <div className="viz-tooltip" style={{ left: `${((L + hover * step + step / 2) / W) * 100}%`, top: `${(y(Math.max(0, data[hover].value)) / H) * 100}%` }}>
          <strong>{data[hover].label}</strong> · {format(data[hover].value)}{data[hover].detail ? ` · ${data[hover].detail}` : ""}
        </div>
      )}
    </div>
  );
}
