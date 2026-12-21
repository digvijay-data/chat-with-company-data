import { Fragment } from "react";

/** Minimal renderer for the assistant's answers: **bold**, [n] citations and paragraphs. */
export function Markdown({ text, onCite }: { text: string; onCite?: (n: number) => void }) {
  return (
    <div className="space-y-3 leading-relaxed text-[15px] text-slate-800">
      {text.split(/\n{2,}/).map((para, i) => (
        <p key={i}>{renderInline(para, onCite)}</p>
      ))}
    </div>
  );
}

function renderInline(s: string, onCite?: (n: number) => void) {
  const parts = s.split(/(\*\*[^*]+\*\*|\[\d+\])/g);
  return parts.map((p, i) => {
    if (p.startsWith("**") && p.endsWith("**")) return <strong key={i} className="font-semibold text-ink">{p.slice(2, -2)}</strong>;
    const m = p.match(/^\[(\d+)\]$/);
    if (m)
      return (
        <button
          key={i}
          onClick={() => onCite?.(Number(m[1]))}
          className="mx-0.5 inline-flex h-[18px] min-w-[18px] items-center justify-center rounded bg-brand-100 px-1 align-text-top text-[11px] font-semibold text-brand-700 hover:bg-brand-500 hover:text-white"
        >
          {m[1]}
        </button>
      );
    return <Fragment key={i}>{p}</Fragment>;
  });
}
