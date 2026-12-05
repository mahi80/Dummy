"use client";
import { useRef, useState } from "react";
import { Check, CircleAlert, Download, FileUp, Send, ShieldCheck, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { iconFor, toneFor } from "@/lib/products";
import { inrShort } from "@/lib/format";
import { cn } from "@/lib/utils";

const CONSENT_TEXT: Record<string, string> = {
  bank_data: "Your bank account and loans with us",
  ckyc: "Your central KYC record",
  bureau: "Your credit bureau (CIBIL) report",
  land_records: "Your land records",
  crop_registry: "What you have sown, from the crop registry",
  gst: "Your GST returns",
};

const TINT = { green: "bg-leaf-soft text-leaf", soil: "bg-soil-soft text-soil", sky: "bg-sky text-sky-dark", mustard: "bg-mustard-soft text-[#6b4f00]" };

type Difference = { answer: string; label: string; typed: string; document: string; as_read: string | null };
type Doc = {
  key: string;
  label: string;
  hint: string;
  doc_id: string | null;
  read?: [string, string][];
  differences?: Difference[];
  problems?: string[];
};

type Q = {
  key: string;
  ask: string;
  kind: string;
  options: [string, string][];
  hint: string;
  placeholder: string;
  unit: string;
  recommendations?: any[];
  documents?: Doc[];
  blocked?: boolean;
  consents?: string[];
};

export function IntakeComposer({
  id,
  q,
  say,
  upload,
  submit,
  busy,
  remove,
  takeValue,
}: {
  id: string;
  q: Q;
  say: (text: string, label?: string) => Promise<void>;
  upload: (kind: string, file: File) => Promise<void>;
  remove?: (kind: string) => Promise<void>;
  takeValue?: (key: string, value: string) => Promise<void>;
  submit: () => Promise<void>;
  busy: boolean;
}) {
  const [text, setText] = useState("");
  const [agree, setAgree] = useState(false);

  if (q.key === "product" && q.recommendations?.length) {
    return (
      <div className="space-y-3">
        {q.recommendations.map((r, i) => {
          const Icon = iconFor(r.product);
          return (
            <div key={r.product} className={cn("rounded-2xl border-2 bg-paper p-4 sm:p-5", i === 0 ? "border-leaf" : "border-line")}>
              <div className="flex items-start gap-3">
                <span className={cn("grid size-11 shrink-0 place-items-center rounded-xl", TINT[toneFor(r.product)])}>
                  <Icon className="size-5" />
                </span>
                <div className="min-w-0 flex-1">
                  {i === 0 && (
                    <span className="mb-1 inline-flex items-center gap-1 rounded-full bg-mustard-soft px-2 py-0.5 text-xs font-bold text-[#6b4f00]">
                      <Sparkles className="size-3" /> Suggested for you
                    </span>
                  )}
                  <h3 className="font-display text-lg font-bold leading-tight">{r.name}</h3>
                  <p className="mt-1 text-sm text-muted">{r.tagline}.</p>
                  {r.why && <p className="mt-2 text-sm"><span className="font-semibold">Why: </span>{r.why}.</p>}
                  <p className="mt-2 text-xs text-muted num">{inrShort(r.amount_min)} to {inrShort(r.amount_max)}</p>
                </div>
              </div>
              <Button className="mt-4 w-full sm:w-auto" variant={i === 0 ? "default" : "outline"} disabled={busy} onClick={() => say(r.product, r.name)}>
                Choose this loan
              </Button>
            </div>
          );
        })}
      </div>
    );
  }

  if (q.kind === "documents" && q.documents) {
    const sent = q.documents.filter((d) => d.doc_id).length;
    return (
      <div className="space-y-3">
        <div className="flex items-baseline justify-between">
          <h3 className="font-display text-lg font-bold">Your documents</h3>
          <span className="text-sm text-muted num">{sent} of {q.documents.length} sent</span>
        </div>
        <ul className="space-y-2.5">
          {q.documents.map((d) => (
            <DocRow key={d.key} id={id} doc={d} busy={busy} upload={upload} remove={remove} takeValue={takeValue} />
          ))}
        </ul>
        <p className="text-xs text-muted">PDF, PNG or JPEG, up to 5 MB. Each one is read as it arrives and compared with what you told us. Check what was read: if it is wrong, use Edit under Your answers.</p>
        {q.blocked && (
          <p role="alert" className="rounded-xl bg-red-soft px-3 py-2 text-sm text-red">
            A document needs your attention: it could not be read, it is not the right kind, or it does not match what you told us. Upload the right one, use the document&rsquo;s value, or remove it before you continue.
          </p>
        )}
        <Button className="w-full sm:w-auto" disabled={busy || q.blocked} onClick={() => say("__done__")}>
          {sent === 0 ? "Continue without documents" : sent === q.documents.length ? "These are right, continue" : "These are right, continue without the rest"}
        </Button>
      </div>
    );
  }

  if (q.kind === "consent") {
    return (
      <div className="space-y-4">
        <div className="flex items-center gap-2">
          <ShieldCheck className="size-5 text-leaf" />
          <h3 className="font-display text-lg font-bold">The bank will read</h3>
        </div>
        <ul className="grid gap-2 sm:grid-cols-2">
          {(q.consents ?? []).map((c) => (
            <li key={c} className="flex items-center gap-2 rounded-xl bg-surface px-3 py-2.5 text-sm">
              <Check className="size-4 text-leaf" /> {CONSENT_TEXT[c] ?? c}
            </li>
          ))}
        </ul>
        <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line p-3 text-sm">
          <input type="checkbox" className="mt-0.5 size-5 accent-[var(--color-leaf)]" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
          I agree to the bank reading these records for this application, for 30 days.
        </label>
        <Button size="lg" className="w-full sm:w-auto" disabled={!agree || busy} onClick={submit}>
          <Send /> Send my application
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* The question this box is waiting for, so it is never a mystery. */}
      <p className="font-semibold text-ink" id="open-question">{q.ask}</p>
      {q.kind === "choice" && (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Answers">
          {q.options.map(([value, label]) => {
            const Icon = q.key === "sector" ? iconFor(value) : null;
            return (
              <button
                key={value}
                disabled={busy}
                onClick={() => say(value, label)}
                className={cn(
                  "flex items-center gap-2 rounded-full border border-line bg-paper px-4 py-2.5 text-[15px] font-semibold transition-colors hover:border-leaf hover:bg-leaf-soft disabled:opacity-50",
                  Icon && "py-3",
                )}
              >
                {Icon && <Icon className="size-[18px] text-leaf" />}
                {label}
              </button>
            );
          })}
        </div>
      )}
      <form
        className="flex gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!text.trim()) return;
          const t = text;
          setText("");
          await say(t);
        }}
      >
        <Input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={q.kind === "choice" ? "Or type your answer" : q.placeholder || "Type your answer"}
          inputMode={q.kind === "amount" || q.kind === "number" || q.kind === "mobile" ? "decimal" : "text"}
          aria-label={q.ask}
          aria-describedby="open-question"
          autoFocus
        />
        <Button type="submit" size="icon" className="shrink-0" disabled={busy || !text.trim()} aria-label="Send">
          <Send />
        </Button>
      </form>
      <p className="text-xs text-muted">{q.hint || 'You can also ask a question, like "what interest will I pay?"'}</p>
    </div>
  );
}

function DocRow({
  id,
  doc,
  busy,
  upload,
  remove,
  takeValue,
}: {
  id: string;
  doc: Doc;
  busy: boolean;
  upload: (kind: string, file: File) => Promise<void>;
  remove?: (kind: string) => Promise<void>;
  takeValue?: (key: string, value: string) => Promise<void>;
}) {
  const differs = doc.differences ?? [];
  const faults = doc.problems ?? [];
  const input = useRef<HTMLInputElement>(null);
  const [sending, setSending] = useState(false);
  return (
    <li className={cn("rounded-xl border p-3.5", differs.length || faults.length ? "border-red/50 bg-red-soft/40" : doc.doc_id ? "border-leaf/40 bg-leaf-soft/60" : "border-line bg-paper")}>
      <div className="flex items-start gap-3">
        <span className={cn("grid size-9 shrink-0 place-items-center rounded-lg", doc.doc_id ? "bg-leaf text-white" : "bg-surface text-muted")}>
          {doc.doc_id ? <Check className="size-4" strokeWidth={3} /> : <FileUp className="size-4" />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-semibold">{doc.label}</p>
          <p className="text-sm text-muted">{doc.hint}</p>
          <p className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-xs">
            <a className="inline-flex items-center gap-1 font-semibold text-leaf underline-offset-2 hover:underline" href={`/api/apply/${id}/dummy/${doc.key}.pdf`} target="_blank" rel="noopener">
              <Download className="size-3.5" /> Dummy copy
            </a>
            <a className="inline-flex items-center gap-1 text-muted underline-offset-2 hover:underline" href={`/api/apply/${id}/dummy/${doc.key}.pdf?faulty=1`} target="_blank" rel="noopener">
              <CircleAlert className="size-3.5" /> One with a mistake
            </a>
            {doc.doc_id && (
              <a className="text-muted underline underline-offset-2" href={`/documents/${doc.doc_id}`} target="_blank" rel="noopener">View sent copy</a>
            )}
          </p>
        </div>
        <input
          ref={input}
          type="file"
          className="sr-only"
          id={`file-${doc.key}`}
          accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            setSending(true);
            await upload(doc.key, f);
            setSending(false);
            e.target.value = "";
          }}
        />
        <Button size="sm" variant={doc.doc_id ? "outline" : "default"} disabled={busy || sending} onClick={() => input.current?.click()}>
          {sending ? "Sending…" : doc.doc_id ? "Replace" : "Upload"}
        </Button>
      </div>
      {doc.doc_id && (doc.read?.length ?? 0) > 0 && (
        <div className="mt-2.5 rounded-lg bg-paper/80 px-3 py-2 text-sm">
          <p className="text-xs font-semibold text-muted">What we read</p>
          <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5">
            {doc.read!.map(([k, v]) => (
              <div key={k} className="flex gap-1.5"><dt className="text-muted">{k}</dt><dd className="font-semibold">{v}</dd></div>
            ))}
          </dl>
        </div>
      )}
      {(differs.length > 0 || faults.length > 0) && (
        <div className="mt-2.5 space-y-2 text-sm" role="alert">
          {faults.map((f) => (
            <p key={f} className="rounded-lg bg-paper px-3 py-2 text-red">{f}</p>
          ))}
          {differs.map((d) => (
            <div key={d.label} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-paper px-3 py-2">
              <span className="text-red">
                {d.label.replace(/ matches.*| within.*| covers.*/, "")}: you gave <strong>{d.typed}</strong>, the document shows <strong>{d.document}</strong>.
              </span>
              {takeValue && d.as_read && (
                <button type="button" disabled={busy} onClick={() => takeValue(d.answer, d.as_read!)} className="font-semibold text-leaf underline underline-offset-2">
                  Use the document&rsquo;s value
                </button>
              )}
            </div>
          ))}
          {remove && (
            <button type="button" disabled={busy} onClick={() => remove(doc.key)} className="text-sm font-semibold text-red underline underline-offset-2">
              Remove this document
            </button>
          )}
        </div>
      )}
    </li>
  );
}
