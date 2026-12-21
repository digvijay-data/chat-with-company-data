"use client";

import { useState } from "react";
import { BarChart3, Database, FileText, Layers, Lock, ShieldCheck, Sparkles, Table2, Workflow } from "lucide-react";
import type { ChatResult } from "@/lib/api";
import { COLLECTION_STYLE } from "@/lib/format";
import { Markdown } from "./Markdown";
import { ResultChart } from "./ResultChart";
import { ResultTable } from "./ResultTable";

const ROUTE = {
  docs: { label: "Documents", icon: FileText, cls: "bg-sky-50 text-sky-700 ring-sky-200" },
  data: { label: "Database", icon: Database, cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  both: { label: "Documents + Database", icon: Layers, cls: "bg-violet-50 text-violet-700 ring-violet-200" },
};

type Tab = "chart" | "table" | "sql" | "trace";

export function AnswerCard({ result }: { result: ChatResult }) {
  const route = ROUTE[result.route];
  const sql = result.sql;
  const hasChart = !!sql?.chart && (sql?.rows.length ?? 0) > 1;
  const hasRows = !!sql && sql.rows.length > 0;
  const [tab, setTab] = useState<Tab>(hasChart ? "chart" : hasRows ? "table" : "trace");
  const [openCite, setOpenCite] = useState<number | null>(null);
  const denied = result.outcome === "denied";

  const tabs: { key: Tab; label: string; icon: typeof BarChart3; show: boolean }[] = [
    { key: "chart", label: "Chart", icon: BarChart3, show: hasChart },
    { key: "table", label: "Result", icon: Table2, show: hasRows },
    { key: "sql", label: "SQL", icon: Database, show: !!sql?.query },
    { key: "trace", label: "How I answered", icon: Workflow, show: true },
  ];

  return (
    <div className="w-full rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200/80">
      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
        <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-medium ring-1 ${route.cls}`}>
          <route.icon size={12} /> {route.label}
        </span>
        {denied && (
          <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 font-medium text-rose-700 ring-1 ring-rose-200">
            <Lock size={12} /> Blocked by access policy
          </span>
        )}
        {result.policy_notes.map((n) => (
          <span key={n} className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 font-medium text-amber-800 ring-1 ring-amber-200">
            <ShieldCheck size={12} /> {n}
          </span>
        ))}
        <span className="ml-auto inline-flex items-center gap-1 text-slate-400">
          <Sparkles size={12} /> {result.engine === "claude" ? "Claude" : "offline engine"} · {Math.round(result.latency_ms)} ms
        </span>
      </div>

      <div className={denied ? "rounded-xl bg-rose-50/60 p-3 ring-1 ring-rose-100" : ""}>
        <Markdown text={result.answer} onCite={(n) => setOpenCite(openCite === n ? null : n)} />
      </div>

      {result.citations.length > 0 && (
        <div className="mt-4 space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wide text-slate-400">Sources</div>
          {result.citations.map((c) => (
            <button
              key={c.n}
              onClick={() => setOpenCite(openCite === c.n ? null : c.n)}
              className={`block w-full rounded-xl border px-3 py-2 text-left transition ${openCite === c.n ? "border-brand-500 bg-brand-50/50" : "border-slate-200 hover:border-slate-300"}`}
            >
              <div className="flex items-center gap-2 text-sm">
                <span className="inline-flex h-5 min-w-5 items-center justify-center rounded bg-brand-100 px-1 text-[11px] font-semibold text-brand-700">{c.n}</span>
                <span className="font-medium text-ink">{c.title}</span>
                <span className="text-slate-400">›</span>
                <span className="truncate text-slate-600">{c.section}</span>
                <span className={`ml-auto rounded-full px-2 py-0.5 text-[11px] ring-1 ${COLLECTION_STYLE[c.collection] ?? COLLECTION_STYLE.general}`}>{c.collection}</span>
              </div>
              {openCite === c.n && <p className="mt-2 whitespace-pre-line text-[13px] leading-relaxed text-slate-600">{c.snippet}</p>}
            </button>
          ))}
        </div>
      )}

      <div className="mt-4 border-t border-slate-100 pt-3">
        <div className="mb-3 flex gap-1">
          {tabs
            .filter((t) => t.show)
            .map((t) => (
              <button
                key={t.key}
                onClick={() => setTab(t.key)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium ${tab === t.key ? "bg-ink text-white" : "text-slate-500 hover:bg-slate-100"}`}
              >
                <t.icon size={13} /> {t.label}
              </button>
            ))}
        </div>
        {tab === "chart" && sql && <ResultChart sql={sql} />}
        {tab === "table" && sql && <ResultTable sql={sql} />}
        {tab === "sql" && sql && (
          <div className="space-y-2">
            <p className="text-xs text-slate-500">
              {sql.explanation} · written by {sql.engine === "claude" ? "Claude" : "the offline semantic layer"}
            </p>
            <pre className="scroll-thin overflow-x-auto rounded-lg bg-slate-900 p-3 text-[12px] leading-relaxed text-slate-100">{sql.query}</pre>
            {sql.executed && (
              <details className="text-xs text-slate-500">
                <summary className="cursor-pointer select-none">Executed after the policy rewrite</summary>
                <pre className="scroll-thin mt-2 overflow-x-auto rounded-lg bg-slate-100 p-3 text-[11px] leading-relaxed text-slate-700">{sql.executed}</pre>
              </details>
            )}
          </div>
        )}
        {tab === "trace" && (
          <ol className="space-y-1.5 text-[13px] text-slate-600">
            {result.trace.map((t, i) => (
              <li key={i} className="flex gap-2">
                <span className="mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-slate-100 text-[10px] font-semibold text-slate-500">{i + 1}</span>
                <span>{t}</span>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}
