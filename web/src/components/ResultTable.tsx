import type { SqlBlock } from "@/lib/api";
import { formatCell } from "@/lib/format";

export function ResultTable({ sql, max = 50 }: { sql: SqlBlock; max?: number }) {
  const rows = sql.rows.slice(0, max);
  return (
    <div className="scroll-thin max-h-80 overflow-auto rounded-lg ring-1 ring-slate-200">
      <table className="min-w-full text-left text-[13px]">
        <thead className="sticky top-0 bg-slate-50 text-slate-500">
          <tr>
            {sql.columns.map((c) => (
              <th key={c} className="whitespace-nowrap px-3 py-2 font-medium">
                {c.replace(/_/g, " ")}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 bg-white">
          {rows.map((r, i) => (
            <tr key={i} className="hover:bg-slate-50">
              {r.map((v, j) => {
                const kind = sql.formats[sql.columns[j]];
                return (
                  <td key={j} className={`whitespace-nowrap px-3 py-1.5 ${typeof v === "number" ? "text-right tabular-nums" : ""}`}>
                    {formatCell(v, kind)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {(sql.rows.length > max || sql.truncated) && (
        <div className="border-t border-slate-100 bg-slate-50 px-3 py-1.5 text-xs text-slate-500">
          Showing {rows.length} of {sql.rows.length}
          {sql.truncated ? "+" : ""} rows
        </div>
      )}
    </div>
  );
}
