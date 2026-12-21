"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Database, FileText, Lock, ShieldCheck } from "lucide-react";
import { api, User } from "@/lib/api";
import { ROLE_STYLE } from "@/lib/format";

const DEMO_USERS = [
  { username: "asha", name: "Asha Menon", role: "admin", label: "Administrator", sees: "Everything + audit log" },
  { username: "vikram", name: "Vikram Rao", role: "executive", label: "Leadership", sees: "All docs incl. board minutes; no salaries" },
  { username: "neha", name: "Neha Gupta", role: "finance", label: "Finance", sees: "Finance docs, sales + invoices + expenses" },
  { username: "farhan", name: "Farhan Khan", role: "hr", label: "Human Resources", sees: "HR docs, payroll, HR expenses only" },
  { username: "priya", name: "Priya Iyer", role: "sales_manager", label: "Sales Manager", sees: "Sales docs, all regions' sales" },
  { username: "arjun", name: "Arjun Patel", role: "sales_rep", label: "Sales Rep · West", sees: "West region rows only, no costs" },
  { username: "meera", name: "Meera Joshi", role: "employee", label: "Employee", sees: "General policies, product catalogue" },
];

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(u = username, p = password) {
    setBusy(true);
    setError("");
    try {
      await api<{ user: User }>("/auth/login", { method: "POST", body: JSON.stringify({ username: u, password: p }) });
      router.replace("/");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden flex-col justify-between overflow-hidden bg-ink p-12 text-white lg:flex">
        <div className="absolute -right-24 -top-24 h-96 w-96 rounded-full bg-brand-600/40 blur-3xl" />
        <div className="absolute -bottom-32 left-10 h-80 w-80 rounded-full bg-teal-500/20 blur-3xl" />
        <div className="relative flex items-center gap-2">
          <div className="grid h-10 w-10 place-items-center rounded-xl bg-brand-500">
            <Database size={20} />
          </div>
          <span className="text-lg font-semibold">Nimbus DataDesk</span>
        </div>
        <div className="relative max-w-lg">
          <h1 className="text-4xl font-semibold leading-tight tracking-tight">Ask your company anything. Get answers you are allowed to see.</h1>
          <p className="mt-4 text-slate-300">
            One assistant over company documents and the company database. Every answer is cited, every query is shown, and every
            request is checked against your role.
          </p>
          <div className="mt-8 space-y-3 text-sm text-slate-200">
            <div className="flex items-center gap-3"><FileText size={16} className="text-brand-100" /> RAG over policies, playbooks, memos and board minutes</div>
            <div className="flex items-center gap-3"><Database size={16} className="text-brand-100" /> Text-to-SQL over orders, invoices, expenses and payroll</div>
            <div className="flex items-center gap-3"><ShieldCheck size={16} className="text-brand-100" /> Role-based access: document, table, column and row level</div>
          </div>
        </div>
        <div className="relative text-xs text-slate-400">Demo company: Nimbus Retail Pvt Ltd (fictional). All data is synthetic.</div>
      </section>

      <section className="flex flex-col justify-center px-6 py-12 sm:px-12">
        <div className="mx-auto w-full max-w-md">
          <h2 className="text-2xl font-semibold tracking-tight">Sign in</h2>
          <p className="mt-1 text-sm text-slate-500">Use a demo account below (password: demo1234).</p>
          <form
            className="mt-6 space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              submit();
            }}
          >
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Username"
              autoComplete="username"
              className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-100"
            />
            <input
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Password"
              type="password"
              autoComplete="current-password"
              className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-100"
            />
            {error && <div className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</div>}
            <button
              disabled={busy || !username || !password}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-600 py-3 font-medium text-white hover:bg-brand-700 disabled:opacity-50"
            >
              <Lock size={16} /> Sign in
            </button>
          </form>

          <div className="mt-8 text-xs font-semibold uppercase tracking-wide text-slate-400">Demo accounts</div>
          <div className="mt-3 grid gap-2">
            {DEMO_USERS.map((u) => (
              <button
                key={u.username}
                onClick={() => {
                  setUsername(u.username);
                  setPassword("demo1234");
                  submit(u.username, "demo1234");
                }}
                className="flex items-center gap-3 rounded-xl bg-white px-3 py-2.5 text-left shadow-sm ring-1 ring-slate-200 transition hover:ring-brand-500"
              >
                <span className={`w-28 shrink-0 rounded-md px-2 py-1 text-center text-[11px] font-medium ${ROLE_STYLE[u.role]}`}>{u.label}</span>
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{u.name}</span>
                  <span className="block truncate text-xs text-slate-500">{u.sees}</span>
                </span>
              </button>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
