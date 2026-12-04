"use client";
import { useState } from "react";
import { Check, Pencil, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export type Editable = {
  key: string;
  label: string;
  shown: string;
  value: string;
  kind: string;
  options: [string, string][];
  placeholder: string;
};

export type Difference = {
  answer: string;
  label: string;
  typed: string;
  document: string;
  as_read: string | null;
  document_label: string;
};

/** What the applicant has told us, each answer correctable in place. */
export function AnswersPanel({
  rows,
  summary,
  busy,
  onEdit,
  differences = [],
}: {
  differences?: Difference[];
  rows?: Editable[];
  summary: [string, string][];
  busy: boolean;
  onEdit?: (key: string, text: string) => Promise<string | null>;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const byLabel = new Map((rows ?? []).map((r) => [r.label, r]));

  async function save(row: Editable) {
    if (!onEdit || !draft.trim()) return;
    const bad = await onEdit(row.key, draft.trim());
    if (bad) setProblem(bad);
    else {
      setOpen(null);
      setProblem(null);
    }
  }

  return (
    <div className="rounded-2xl border border-line bg-paper p-5">
      <h2 className="font-display font-bold">Your answers</h2>
      {onEdit && <p className="mt-1 text-xs text-muted">Something wrong? Change it here before you send the application.</p>}
      <dl className="mt-3 space-y-2.5 text-sm">
        {summary.map(([k, v]) => {
          const row = byLabel.get(k) ?? (rows ?? []).find((r) => r.shown === v);
          const editing = row && open === row.key;
          const differs = row ? differences.filter((d) => d.answer === row.key) : [];
          return (
            <div key={k} className="group">
              <dt className="text-xs text-muted">{k}</dt>
              {!editing ? (
                <dd className="flex items-start gap-2">
                  <span className="min-w-0 flex-1 break-words font-semibold">{v}</span>
                  {row && onEdit && (
                    <button
                      type="button"
                      onClick={() => { setOpen(row.key); setDraft(row.value); setProblem(null); }}
                      className="inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium text-leaf hover:bg-leaf-soft focus-visible:outline-2 focus-visible:outline-leaf"
                      aria-label={`Edit ${k}`}
                    >
                      <Pencil className="size-3.5" /> Edit
                    </button>
                  )}
                </dd>
              ) : null}
              {!editing && differs.map((d) => (
                <div key={d.document_label + d.label} className="mt-1.5 rounded-lg bg-mustard-soft px-2.5 py-2 text-xs text-soil" role="status">
                  Your {d.document_label.toLowerCase()} shows <strong className="text-ink">{d.document}</strong>.
                  {onEdit && d.as_read && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onEdit(d.answer, d.as_read!)}
                      className="ml-1 font-semibold text-leaf underline underline-offset-2 hover:text-leaf-dark"
                    >
                      Use the document&rsquo;s value
                    </button>
                  )}
                </div>
              ))}
              {!editing ? null : (
                <dd className="mt-1">
                  <form onSubmit={(e) => { e.preventDefault(); save(row); }} className="flex gap-1.5">
                    {row.kind === "choice" && row.options.length > 0 ? (
                      <select
                        value={draft}
                        onChange={(e) => setDraft(e.target.value)}
                        className="h-9 min-w-0 flex-1 rounded-md border border-line bg-paper px-2 text-sm"
                        aria-label={k}
                        autoFocus
                      >
                        {row.options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                      </select>
                    ) : (
                      <Input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={row.placeholder} aria-label={k} className="h-9" autoFocus />
                    )}
                    <Button type="submit" size="icon" className="size-9 shrink-0" disabled={busy} aria-label={`Save ${k}`}><Check /></Button>
                    <Button type="button" size="icon" variant="ghost" className="size-9 shrink-0" onClick={() => setOpen(null)} aria-label="Cancel"><X /></Button>
                  </form>
                  {problem && <p className="mt-1 text-xs text-red" role="alert">{problem}</p>}
                </dd>
              )}
            </div>
          );
        })}
      </dl>
    </div>
  );
}
