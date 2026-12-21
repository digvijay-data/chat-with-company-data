"use client";

import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { SqlBlock } from "@/lib/api";
import { axisTick, formatCell } from "@/lib/format";

const PALETTE = ["#4f6bed", "#14b8a6", "#f59e0b", "#e11d48", "#8b5cf6", "#0ea5e9"];

export function ResultChart({ sql }: { sql: SqlBlock }) {
  const chart = sql.chart;
  if (!chart || !sql.rows.length) return null;
  const xi = sql.columns.indexOf(chart.x);
  const yi = sql.columns.indexOf(chart.y);
  if (xi < 0 || yi < 0) return null;
  const kind = sql.formats[chart.y];
  const si = chart.series ? sql.columns.indexOf(chart.series) : -1;

  let data: Record<string, string | number | null>[];
  let keys: string[];
  if (si >= 0) {
    const byX = new Map<string, Record<string, string | number | null>>();
    const seriesSet = new Set<string>();
    for (const r of sql.rows) {
      const x = String(r[xi]);
      const s = String(r[si]);
      seriesSet.add(s);
      if (!byX.has(x)) byX.set(x, { x });
      byX.get(x)![s] = r[yi] as number;
    }
    data = [...byX.values()];
    keys = [...seriesSet].slice(0, 6);
  } else {
    data = sql.rows.slice(0, 40).map((r) => ({ x: String(r[xi]), [chart.y]: r[yi] as number }));
    keys = [chart.y];
  }

  const common = {
    data,
    margin: { top: 8, right: 12, bottom: 4, left: 4 },
  };
  const axes = (
    <>
      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
      <XAxis dataKey="x" tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={{ stroke: "#cbd5e1" }} interval="preserveStartEnd" />
      <YAxis tickFormatter={(v) => axisTick(v, kind)} tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} width={64} />
      <Tooltip formatter={(v) => formatCell(v as number, kind)} contentStyle={{ borderRadius: 8, fontSize: 12 }} />
      {keys.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
    </>
  );
  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        {chart.type === "line" ? (
          <LineChart {...common}>
            {axes}
            {keys.map((k, i) => (
              <Line key={k} type="monotone" dataKey={k} stroke={PALETTE[i % PALETTE.length]} strokeWidth={2.2} dot={data.length < 16} />
            ))}
          </LineChart>
        ) : (
          <BarChart {...common}>
            {axes}
            {keys.map((k, i) => (
              <Bar key={k} dataKey={k} fill={PALETTE[i % PALETTE.length]} radius={[4, 4, 0, 0]} maxBarSize={56} />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}
