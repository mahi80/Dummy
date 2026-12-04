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

/** What the applicant has told us, each answer correctable in place. */
export function AnswersPanel({
  rows,
  summary,
  busy,
  onEdit,
}: {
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
              ) : (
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
