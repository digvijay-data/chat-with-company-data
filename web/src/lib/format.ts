function indianGroup(n: number): string {
  const s = Math.abs(Math.round(n)).toString();
  if (s.length <= 3) return (n < 0 ? "-" : "") + s;
  const tail = s.slice(-3);
  let head = s.slice(0, -3);
  const parts: string[] = [];
  while (head.length > 2) {
    parts.unshift(head.slice(-2));
    head = head.slice(0, -2);
  }
  if (head) parts.unshift(head);
  return (n < 0 ? "-" : "") + parts.join(",") + "," + tail;
}

export function inr(v: number): string {
  const a = Math.abs(v);
  if (a >= 1e7) return `₹${(v / 1e7).toFixed(2)} Cr`;
  if (a >= 1e5) return `₹${(v / 1e5).toFixed(2)} L`;
  return `₹${indianGroup(v)}`;
}

export function formatCell(v: unknown, kind?: string): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") {
    if (kind === "inr") return inr(v);
    if (kind === "pct") return `${v.toFixed(1)}%`;
    if (kind === "int") return indianGroup(v);
    return Number.isInteger(v) ? String(v) : v.toLocaleString("en-IN", { maximumFractionDigits: 2 });
  }
  return String(v);
}

export function axisTick(v: number, kind?: string): string {
  if (kind === "inr") {
    const a = Math.abs(v);
    const trim = (x: number) => x.toFixed(1).replace(/\.0$/, "");
    if (a >= 1e7) return `₹${trim(v / 1e7)}Cr`;
    if (a >= 1e5) return `₹${trim(v / 1e5)}L`;
    if (a >= 1e3) return `₹${(v / 1e3).toFixed(0)}k`;
    return `₹${v}`;
  }
  if (kind === "pct") return `${v}%`;
  return v.toLocaleString("en-IN");
}

export const COLLECTION_STYLE: Record<string, string> = {
  general: "bg-slate-100 text-slate-700 ring-slate-200",
  sales: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  finance: "bg-amber-50 text-amber-800 ring-amber-200",
  "hr-policy": "bg-sky-50 text-sky-700 ring-sky-200",
  "hr-confidential": "bg-rose-50 text-rose-700 ring-rose-200",
  leadership: "bg-violet-50 text-violet-700 ring-violet-200",
};

export const ROLE_STYLE: Record<string, string> = {
  admin: "bg-ink text-white",
  executive: "bg-violet-600 text-white",
  finance: "bg-amber-500 text-white",
  hr: "bg-sky-600 text-white",
  sales_manager: "bg-emerald-600 text-white",
  sales_rep: "bg-teal-600 text-white",
  employee: "bg-slate-500 text-white",
};
