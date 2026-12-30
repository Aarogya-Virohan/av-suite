'use client';

import { useEffect, useRef, useState } from 'react';
import { formatDate } from '@/lib/format';
import { CHART, trendLayout, trendSummary } from '@/lib/trend';
import type { TrendSeries } from '@/lib/types';
import { Card } from '@/components/ui/brand';

// Lightest tint for the lowest band. Bands are also named beside or below the chart,
// so colour is never the only cue (SRS 3.6).
const TINTS = [
  'var(--color-card)',
  'var(--color-warn-wash)',
  '#f3e3c9',
  '#f0d0bd',
  'var(--color-danger-wash)',
];

const tint = (level: number) => TINTS[Math.min(level, TINTS.length - 1)];

/** The width the chart really has, so its labels keep their size and nothing is cut. */
function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(CHART.width);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(([entry]) => {
      const w = Math.floor(entry.contentRect.width);
      if (w > 0) setWidth(Math.max(w, 220));
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return { ref, width };
}

export function TrendChart({ series }: { series: TrendSeries }) {
  const { ref, width } = useWidth();
  const L = trendLayout(series, width);
  const n = series.points.length;
  const summary = trendSummary(series);

  return (
    <Card className="min-w-0 p-4">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-semibold text-ink">{series.label}</p>
        <p className="text-xs text-muted">
          {n} result{n === 1 ? '' : 's'} · score 0 to {series.max_score}
        </p>
      </div>
      <div ref={ref} className="min-w-0 overflow-hidden">
        <svg
          viewBox={`0 0 ${L.width} ${L.height}`}
          className="h-auto w-full"
          role="img"
          aria-label={summary}
          style={{ fontFamily: 'inherit' }}
        >
          {L.bands.map((b) => (
            <g key={b.label}>
              <rect
                x={L.plot.left}
                y={b.y}
                width={L.plot.width}
                height={b.height}
                fill={tint(b.level)}
                stroke="var(--color-line)"
                strokeWidth={0.6}
              />
              {L.narrow ? null : (
                <text x={L.plot.left + L.plot.width + 6} y={b.y + b.height / 2 + 3.5} fontSize={10} fill="var(--color-muted)">
                  {b.label} ({b.range})
                </text>
              )}
            </g>
          ))}
          {[0, series.max_score].map((v) => (
            <text
              key={v}
              x={L.plot.left - 5}
              y={L.plot.top + L.plot.height - (v / Math.max(series.max_score, 1)) * L.plot.height + 3.5}
              fontSize={10}
              textAnchor="end"
              fill="var(--color-muted)"
            >
              {v}
            </text>
          ))}
          {L.referralY !== null ? (
            <g>
              <line
                x1={L.plot.left}
                x2={L.plot.left + L.plot.width}
                y1={L.referralY}
                y2={L.referralY}
                stroke="var(--color-danger)"
                strokeWidth={1}
                strokeDasharray="4 3"
              />
              <text
                x={L.plot.left + L.plot.width - 4}
                y={L.referralY - 4}
                fontSize={9.5}
                textAnchor="end"
                fill="var(--color-danger)"
              >
                Referral from {series.referral_from}
              </text>
            </g>
          ) : null}
          {L.points.length > 1 ? (
            <polyline
              points={L.points.map((p) => `${p.x},${p.y}`).join(' ')}
              fill="none"
              stroke="var(--color-midnight)"
              strokeWidth={1.8}
            />
          ) : null}
          {L.points.map((p, i) => (
            <g key={`${p.date}-${i}`}>
              <circle cx={p.x} cy={p.y} r={4} fill={p.referral ? 'var(--color-danger)' : 'var(--color-midnight)'}>
                <title>{`${formatDate(p.date)}: ${p.score}, ${p.band}`}</title>
              </circle>
              {L.showValues ? (
                <text x={p.x} y={p.y - 8} fontSize={10.5} fontWeight={700} textAnchor="middle" fill="var(--color-ink)">
                  {p.score}
                </text>
              ) : null}
            </g>
          ))}
          {L.ticks.map((t) => (
            <text key={`${t.date}-${t.x}`} x={t.x} y={L.height - 8} fontSize={10} textAnchor={t.anchor} fill="var(--color-muted)">
              {formatDate(t.date)}
            </text>
          ))}
        </svg>
      </div>
      {L.narrow ? (
        <ul aria-label="Score levels" className="mt-2 space-y-1 text-xs text-ink-2">
          {[...L.bands].reverse().map((b) => (
            <li key={b.label} className="flex items-center gap-2">
              <span aria-hidden="true" className="h-3.5 w-3.5 shrink-0 rounded border border-slate-300" style={{ background: tint(b.level) }} />
              {b.label} ({b.range})
            </li>
          ))}
        </ul>
      ) : null}
      {n === 1 ? <p className="mt-1 text-xs text-muted">One result so far. The trend shows from the second result.</p> : null}
      <table className="sr-only">
        <caption>{series.label} results</caption>
        <thead>
          <tr>
            <th>Date</th>
            <th>Score</th>
            <th>Band</th>
          </tr>
        </thead>
        <tbody>
          {series.points.map((p) => (
            <tr key={p.session_id}>
              <td>{formatDate(p.completed_at)}</td>
              <td>{p.score}</td>
              <td>{p.band_label}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
