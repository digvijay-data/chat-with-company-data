"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Check, EyeOff, Filter, Minus } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { COLLECTION_STYLE, ROLE_STYLE } from "@/lib/format";

type Event = {
  id: number;
  ts: string;
  username: string;
  role: string;
  question: string;
  route: string;
  outcome: string;
  tables: string[];
  doc_ids: string[];
  denied_resource: string;
  engine: string;
  latency_ms: number;
};
type Audit = { events: Event[]; stats: { by_outcome: Record<string, number>; by_role: Record<string, number> } };
type Policy = {
  collections: string[];
  tables: string[];
  roles: {
    role: string;
    label: string;
    collections: string[];
    tables: string[];
    hidden_columns: Record<string, string[]>;
    row_filters: Record<string, string>;
  }[];
};

const OUTCOME: Record<string, string> = {
  answered: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  denied: "bg-rose-50 text-rose-700 ring-rose-200",
  no_answer: "bg-slate-100 text-slate-600 ring-slate-200",
  error: "bg-amber-50 text-amber-800 ring-amber-200",
};

export default function AdminPage() {
  const router = useRouter();
  const [audit, setAudit] = useState<Audit | null>(null);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [filter, setFilter] = useState<string>("");
  const [error, setError] = useState("");

  useEffect(() => {
    const q = filter ? `?outcome=${filter}` : "";
    Promise.all([api<Audit>(`/admin/audit${q}`), api<Policy>("/admin/policy")])
      .then(([a, p]) => {
        setAudit(a);
        setPolicy(p);
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
        else setError((e as Error).message);
      });
  }, [filter, router]);

  if (error) return <div className="p-10 text-rose-700">{error}</div>;
  if (!audit || !policy) return <div className="grid h-screen place-items-center text-slate-400">Loading…</div>;
  const total = Object.values(audit.stats.by_outcome).reduce((a, b) => a + b, 0);

  return (
    <div className="mx-auto max-w-7xl px-6 py-8">
      <Link href="/" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-ink">
        <ArrowLeft size={14} /> Back to chat
      </Link>
      <h1 className="mt-3 text-2xl font-semibold tracking-tight">Audit log & access policy</h1>
      <p className="text-sm text-slate-500">Every question is logged with the route taken, the tables and documents touched, and any access denial.</p>

      <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          ["Questions", total, ""],
          ["Answered", audit.stats.by_outcome.answered ?? 0, "answered"],
          ["Blocked by policy", audit.stats.by_outcome.denied ?? 0, "denied"],
          ["No answer found", audit.stats.by_outcome.no_answer ?? 0, "no_answer"],
        ].map(([label, n, key]) => (
          <button
            key={label as string}
            onClick={() => setFilter(filter === key ? "" : (key as string))}
            className={`rounded-2xl bg-white p-4 text-left shadow-sm ring-1 transition ${filter === key && key ? "ring-brand-500" : "ring-slate-200 hover:ring-slate-300"}`}
          >
            <div className="text-xs font-medium text-slate-500">{label}</div>
            <div className="mt-1 text-2xl font-semibold tabular-nums">{n}</div>
          </button>
        ))}
      </div>

      <div className="mt-6 overflow-hidden rounded-2xl bg-white shadow-sm ring-1 ring-slate-200">
        <div className="scroll-thin max-h-[420px] overflow-auto">
          <table className="min-w-full text-left text-[13px]">
            <thead className="sticky top-0 bg-slate-50 text-slate-500">
              <tr>
                {["Time (UTC)", "User", "Question", "Route", "Outcome", "Touched"].map((h) => (
                  <th key={h} className="px-3 py-2 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {audit.events.map((e) => (
                <tr key={e.id} className="align-top hover:bg-slate-50">
                  <td className="whitespace-nowrap px-3 py-2 text-slate-500">{e.ts.replace("T", " ").slice(0, 16)}</td>
                  <td className="whitespace-nowrap px-3 py-2">
                    <span className="font-medium">{e.username}</span>{" "}
                    <span className={`ml-1 rounded px-1.5 py-0.5 text-[10px] ${ROLE_STYLE[e.role]}`}>{e.role}</span>
                  </td>
                  <td className="max-w-md px-3 py-2 text-slate-700">{e.question}</td>
                  <td className="px-3 py-2 text-slate-500">{e.route}</td>
                  <td className="px-3 py-2">
                    <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${OUTCOME[e.outcome] ?? OUTCOME.error}`}>{e.outcome.replace("_", " ")}</span>
                    {e.denied_resource && <div className="mt-1 font-mono text-[11px] text-rose-600">{e.denied_resource}</div>}
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px] text-slate-500">
                    {[...e.tables, ...e.doc_ids].join(", ") || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <h2 className="mt-10 text-lg font-semibold">Access policy (policy.yaml)</h2>
      <div className="mt-3 overflow-x-auto rounded-2xl bg-white shadow-sm ring-1 ring-slate-200">
        <table className="min-w-full text-[13px]">
          <thead className="bg-slate-50 text-slate-500">
            <tr>
              <th className="px-3 py-2 text-left font-medium">Role</th>
              {policy.collections.map((c) => (
                <th key={c} className="px-2 py-2 font-medium">
                  <span className={`rounded-full px-2 py-0.5 text-[11px] ring-1 ${COLLECTION_STYLE[c] ?? ""}`}>{c}</span>
                </th>
              ))}
              {policy.tables.map((t) => (
                <th key={t} className="px-2 py-2 font-mono text-[11px] font-medium">{t}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {policy.roles.map((r) => (
              <tr key={r.role}>
                <td className="whitespace-nowrap px-3 py-2">
                  <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${ROLE_STYLE[r.role]}`}>{r.label}</span>
                </td>
                {policy.collections.map((c) => (
                  <td key={c} className="px-2 py-2 text-center">
                    {r.collections.includes(c) ? <Check size={15} className="mx-auto text-emerald-600" /> : <Minus size={15} className="mx-auto text-slate-300" />}
                  </td>
                ))}
                {policy.tables.map((t) => {
                  const ok = r.tables.includes(t);
                  const hidden = r.hidden_columns[t];
                  const rf = r.row_filters[t];
                  return (
                    <td key={t} className="px-2 py-2 text-center">
                      {!ok ? (
                        <Minus size={15} className="mx-auto text-slate-300" />
                      ) : (
                        <div className="flex flex-col items-center gap-0.5">
                          <Check size={15} className="text-emerald-600" />
                          {hidden && <span title={hidden.join(", ")} className="inline-flex items-center gap-0.5 text-[10px] text-slate-500"><EyeOff size={10} />{hidden.length} col</span>}
                          {rf && <span title={rf} className="inline-flex items-center gap-0.5 text-[10px] text-amber-700"><Filter size={10} />rows</span>}
                        </div>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
