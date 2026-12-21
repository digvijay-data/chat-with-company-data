export type User = { username: string; name: string; role: string; role_label: string; region: string };

export type Citation = { n: number; doc_id: string; title: string; section: string; collection: string; snippet: string };

export type SqlBlock = {
  query: string;
  executed: string;
  explanation: string;
  engine: string;
  columns: string[];
  rows: (string | number | null)[][];
  truncated: boolean;
  formats: Record<string, string>;
  chart: { type: "bar" | "line"; x: string; y: string; series?: string } | null;
};

export type ChatResult = {
  answer: string;
  route: "docs" | "data" | "both";
  route_reason: string;
  outcome: "answered" | "denied" | "no_answer" | "error";
  engine: string;
  citations: Citation[];
  sql: SqlBlock | null;
  policy_notes: string[];
  denied_resource: string;
  trace: string[];
  latency_ms: number;
};

export type Access = {
  user: User;
  collections: string[];
  documents: { doc_id: string; title: string; collection: string; updated: string }[];
  tables: { table: string; columns: string[]; hidden_columns: string[]; row_filter: string | null }[];
  mode: "demo" | "live";
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}
