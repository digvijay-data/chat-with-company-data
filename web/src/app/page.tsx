"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowUp, Database, EyeOff, FileText, Filter, LogOut, MessageSquarePlus, Shield } from "lucide-react";
import { AnswerCard } from "@/components/AnswerCard";
import { Access, api, ApiError, ChatResult } from "@/lib/api";
import { COLLECTION_STYLE, ROLE_STYLE } from "@/lib/format";
import { SUGGESTIONS } from "@/lib/suggestions";

type Msg = { id: number; question: string; result?: ChatResult; error?: string };

export default function ChatPage() {
  const router = useRouter();
  const [access, setAccess] = useState<Access | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api<Access>("/me/access")
      .then(setAccess)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
      });
  }, [router]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [msgs]);

  async function ask(q: string) {
    const question = q.trim();
    if (!question || busy) return;
    const id = Date.now();
    const history = msgs
      .filter((m) => m.result)
      .slice(-3)
      .map((m) => ({ question: m.question, sql: m.result?.sql?.query ?? null }));
    setMsgs((m) => [...m, { id, question }]);
    setInput("");
    setBusy(true);
    try {
      const result = await api<ChatResult>("/chat", { method: "POST", body: JSON.stringify({ question, history }) });
      setMsgs((m) => m.map((x) => (x.id === id ? { ...x, result } : x)));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return router.replace("/login");
      setMsgs((m) => m.map((x) => (x.id === id ? { ...x, error: (e as Error).message } : x)));
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => null);
    router.replace("/login");
  }

  if (!access) return <div className="grid h-screen place-items-center text-slate-400">Loading…</div>;
  const { user } = access;
  const suggestions = SUGGESTIONS[user.role] ?? SUGGESTIONS.employee;

  return (
    <div className="flex h-screen overflow-hidden">
      {/* Sidebar */}
      <aside className="scroll-thin hidden w-80 shrink-0 flex-col overflow-y-auto border-r border-slate-200 bg-white lg:flex">
        <div className="flex items-center gap-2 px-5 pb-4 pt-5">
          <div className="grid h-9 w-9 place-items-center rounded-xl bg-brand-600 text-white">
            <Database size={18} />
          </div>
          <div>
            <div className="text-[15px] font-semibold leading-tight">Nimbus DataDesk</div>
            <div className="text-xs text-slate-500">Chat with your company data</div>
          </div>
        </div>

        <div className="mx-4 rounded-xl bg-slate-50 p-3 ring-1 ring-slate-200">
          <div className="flex items-center gap-3">
            <div className="grid h-9 w-9 place-items-center rounded-full bg-white text-sm font-semibold text-slate-700 ring-1 ring-slate-200">
              {user.name.split(" ").map((p) => p[0]).join("")}
            </div>
            <div className="min-w-0">
              <div className="truncate text-sm font-medium">{user.name}</div>
              <div className="mt-0.5 flex items-center gap-1.5">
                <span className={`rounded-md px-1.5 py-0.5 text-[11px] font-medium ${ROLE_STYLE[user.role] ?? "bg-slate-500 text-white"}`}>{user.role_label}</span>
                {user.region !== "All" && <span className="text-[11px] text-slate-500">{user.region} region</span>}
              </div>
            </div>
          </div>
        </div>

        <div className="px-5 pt-5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-400">
            <Shield size={13} /> What you can access
          </div>
          <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-slate-600">
            <FileText size={13} /> {access.documents.length} {access.documents.length === 1 ? "document" : "documents"}
          </div>
          <div className="mb-3 flex flex-wrap gap-1">
            {access.collections.map((c) => (
              <span key={c} className={`rounded-full px-2 py-0.5 text-[11px] ring-1 ${COLLECTION_STYLE[c] ?? COLLECTION_STYLE.general}`}>{c}</span>
            ))}
          </div>
          <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-slate-600">
            <Database size={13} /> {access.tables.length} {access.tables.length === 1 ? "table" : "tables"}
          </div>
          <ul className="space-y-1">
            {access.tables.map((t) => (
              <li key={t.table} className="rounded-lg px-2 py-1 text-[13px] hover:bg-slate-50">
                <div className="font-mono text-[12.5px] text-slate-800">{t.table}</div>
                {t.hidden_columns.length > 0 && (
                  <div className="flex items-center gap-1 text-[11px] text-slate-500">
                    <EyeOff size={11} /> hidden: {t.hidden_columns.join(", ")}
                  </div>
                )}
                {t.row_filter && (
                  <div className="flex items-center gap-1 text-[11px] text-amber-700">
                    <Filter size={11} /> {t.row_filter}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>

        <div className="mt-auto space-y-1 p-4">
          {user.role === "admin" && (
            <Link href="/admin" className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">
              <Shield size={15} /> Audit log & access policy
            </Link>
          )}
          <button onClick={() => setMsgs([])} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">
            <MessageSquarePlus size={15} /> New conversation
          </button>
          <button onClick={logout} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">
            <LogOut size={15} /> Sign out
          </button>
          <div className="px-3 pt-2 text-[11px] text-slate-400">
            Mode: {access.mode === "live" ? "Claude (live)" : "offline demo engine"}
          </div>
        </div>
      </aside>

      {/* Chat */}
      <main className="flex min-w-0 flex-1 flex-col">
        <div className="scroll-thin flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl px-6 py-8">
            {msgs.length === 0 && (
              <div className="pt-10">
                <h1 className="text-3xl font-semibold tracking-tight text-ink">Hi {user.name.split(" ")[0]}, what do you want to know?</h1>
                <p className="mt-2 text-slate-500">
                  Ask about policies, numbers or both. I answer from company documents and the company database, and only from
                  what your role ({user.role_label}) is allowed to see.
                </p>
                <div className="mt-8 grid gap-3 sm:grid-cols-2">
                  {suggestions.map((s) => (
                    <button
                      key={s}
                      onClick={() => ask(s)}
                      className="rounded-xl bg-white p-4 text-left text-sm text-slate-700 shadow-sm ring-1 ring-slate-200 transition hover:-translate-y-0.5 hover:ring-brand-500"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="space-y-6">
              {msgs.map((m) => (
                <div key={m.id} className="space-y-3">
                  <div className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl rounded-br-md bg-brand-600 px-4 py-2.5 text-[15px] text-white shadow-sm">{m.question}</div>
                  </div>
                  {m.result && <AnswerCard result={m.result} />}
                  {m.error && <div className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700 ring-1 ring-rose-200">{m.error}</div>}
                  {!m.result && !m.error && (
                    <div className="flex items-center gap-2 text-sm text-slate-400">
                      <span className="h-2 w-2 animate-pulse rounded-full bg-brand-500" /> Checking documents and data you can access…
                    </div>
                  )}
                </div>
              ))}
            </div>
            <div ref={bottom} />
          </div>
        </div>
        <div className="border-t border-slate-200 bg-white/80 backdrop-blur">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              ask(input);
            }}
            className="mx-auto flex max-w-3xl items-end gap-2 px-6 py-4"
          >
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  ask(input);
                }
              }}
              rows={1}
              placeholder="Ask about revenue, receivables, policies, targets…"
              className="max-h-40 min-h-[46px] flex-1 resize-none rounded-xl border border-slate-300 bg-white px-4 py-3 text-[15px] outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-100"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              aria-label="Send"
              className="grid h-[46px] w-[46px] place-items-center rounded-xl bg-brand-600 text-white transition hover:bg-brand-700 disabled:opacity-40"
            >
              <ArrowUp size={18} />
            </button>
          </form>
        </div>
      </main>
    </div>
  );
}
