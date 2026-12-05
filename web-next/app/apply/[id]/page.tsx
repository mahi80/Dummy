"use client";
import { use, useEffect, useRef, useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { ArrowLeft, Clock3, FileUp, HelpCircle, RefreshCw, Send, ShieldAlert } from "lucide-react";
import { Message, Working, type Msg } from "@/components/chat/message";
import { IntakeComposer } from "@/components/chat/composer";
import { OfferCard } from "@/components/chat/offer-card";
import { AnswersPanel } from "@/components/chat/answers-panel";
import { JourneyLine } from "@/components/journey-line";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { fetcher, post } from "@/lib/api";
import { ProductIcon } from "@/lib/products";

const POLL: Record<string, number> = { working: 1000, officer: 3000, documents: 6000, offer: 6000 };

export default function ChatPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const url = `/api/apply/${id}/live`;
  const { data, mutate } = useSWR<any>(url, fetcher, {
    refreshInterval: (d: any) => POLL[d?.step] ?? 0,
    revalidateOnFocus: true,
  });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const count = data?.thread?.length ?? 0;

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [count, data?.step]);

  async function act(path: string, body?: FormData | Record<string, string>) {
    setBusy(true);
    setProblem(null);
    try {
      const next = await post(`/api/apply/${id}/${path}`, body);
      if (next.redirect) window.location.href = next.redirect;
      else {
        setProblem(next.problem ?? null);
        await mutate(next, { revalidate: false });
      }
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "That did not go through. Try again.");
    } finally {
      setBusy(false);
    }
  }

  /** Correct one answer; returns the problem to show beside it, if any. */
  async function edit(key: string, text: string): Promise<string | null> {
    setBusy(true);
    try {
      const next = await post(`/api/apply/${id}/edit`, { key, text });
      await mutate(next, { revalidate: false });
      return next.problem ?? null;
    } catch (e) {
      return e instanceof Error ? e.message : "That did not go through. Try again.";
    } finally {
      setBusy(false);
    }
  }

  if (!data) return <div className="mx-auto max-w-3xl px-4 py-10"><div className="h-40 animate-pulse rounded-2xl bg-paper" /></div>;

  const step: string = data.step;
  const product = data.case?.product ?? data.question?.recommendations?.[0]?.product;

  return (
    <div className="mx-auto grid max-w-6xl gap-8 px-4 py-6 sm:px-6 lg:grid-cols-[1fr_280px]">
      <div className="min-w-0">
        <Link href="/apply" className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-ink">
          <ArrowLeft className="size-4" /> My applications
        </Link>
        <header className="mt-4 flex items-center gap-3">
          <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-leaf-soft text-leaf">
            <ProductIcon product={step === "intake" ? null : data.case?.product} className="size-6" />
          </span>
          <div className="min-w-0">
            <h1 className="truncate font-display text-2xl font-bold sm:text-3xl">{step === "intake" ? "New application" : data.product_name}</h1>
            <p className="text-sm text-muted">
              <span className="font-mono">{id}</span>
              {data.chat_model && ", assistant: language model, checked"}
            </p>
          </div>
        </header>

        {data.stations?.length > 0 && (
          <div className="mt-6 rounded-2xl border border-line bg-paper px-3 pt-4 pb-3">
            <JourneyLine stations={data.stations} />
          </div>
        )}

        <ol className="mt-6 space-y-4" aria-label="Conversation" aria-live="polite">
          {data.thread.map((m: Msg, i: number) => <Message key={i} m={m} />)}
          {step === "working" && <Working />}
        </ol>

        {problem && step !== "intake" && (
          <p role="alert" className="mt-4 rounded-xl bg-red-soft px-4 py-3 text-sm text-red">{problem}</p>
        )}

        <div ref={end} className="mt-6 scroll-mb-6">
          {data.read_only ? (
            <p className="rounded-xl bg-sky p-4 text-sm">You are reading this conversation as an underwriter. Only the applicant can answer here.</p>
          ) : step === "intake" && data.question ? (
            <div className="rounded-3xl border border-line bg-paper p-4 shadow-[0_1px_0_rgba(16,38,26,0.04)] sm:p-5">
              {problem && <p role="alert" className="mb-3 text-sm font-semibold text-red">{problem}</p>}
              <IntakeComposer
                id={id}
                q={data.question}
                busy={busy}
                say={(text, label) => act("say", label ? { text, label } : { text })}
                upload={async (kind, file) => {
                  const f = new FormData();
                  f.append("file", file);
                  await act(`upload/${kind}`, f);
                }}
                submit={() => act("submit", { agree: "1" })}
                remove={(kind) => act(`remove/${kind}`, {})}
                takeValue={(key, value) => act("edit", { key, text: value })}
              />
            </div>
          ) : step === "documents" ? (
            <DocumentRequests id={id} data={data} busy={busy} act={act} />
          ) : step === "offer" && data.offer ? (
            <OfferCard id={id} offer={data.offer} tailoring={data.tailoring} busy={busy} answer={(accept) => act("offer", { answer: accept ? "accept" : "decline" })} />
          ) : step === "officer" ? (
            <div className="flex items-start gap-3 rounded-2xl bg-mustard-soft p-4">
              <Clock3 className="mt-0.5 size-5 shrink-0" />
              <p className="text-sm">We are processing your loan request. A loan officer is reviewing it, and the answer will appear here. You can sign out and sign in later to check the status.</p>
            </div>
          ) : step === "failed" ? (
            <Button onClick={() => act("retry")} disabled={busy}><RefreshCw /> Try again</Button>
          ) : null}
        </div>

        {step !== "intake" && !data.read_only && <AskBox onAsk={(q) => act("ask", { question: q })} busy={busy} />}
      </div>

      <aside>
        <div className="space-y-4 lg:sticky lg:top-24">
          {data.summary?.length > 0 && (
            <AnswersPanel
              rows={data.editable}
              differences={data.differences}
              summary={data.summary}
              busy={busy}
              onEdit={step === "intake" && !data.read_only ? edit : undefined}
            />
          )}
          <div className="rounded-2xl bg-sky p-5 text-sm">
            <HelpCircle className="size-5 text-sky-dark" />
            <p className="mt-2">Ask anything in the chat, like <em>&ldquo;when do I repay?&rdquo;</em> The answer comes from the bank&apos;s policy, with the clause named.</p>
          </div>
          {product && step !== "intake" && (
            <div className="rounded-2xl border border-line bg-paper p-5 text-sm text-muted">
              <ShieldAlert className="size-5 text-leaf" />
              <p className="mt-2">The decision is made by the bank&apos;s written rules, not by the assistant. A person checks anything unusual.</p>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}

function DocumentRequests({ id, data, busy, act }: { id: string; data: any; busy: boolean; act: (p: string, b?: FormData) => Promise<void> }) {
  const form = useRef<HTMLFormElement>(null);
  const send = (extra?: Record<string, string>) => {
    const f = new FormData(form.current ?? undefined);
    for (const [k, v] of Object.entries(extra ?? {})) f.append(k, v);
    return act("documents", f);
  };
  return (
    <form ref={form} onSubmit={(e) => { e.preventDefault(); send(); }} className="space-y-4 rounded-3xl border-2 border-mustard bg-paper p-5">
      <div className="flex items-center gap-2">
        <FileUp className="size-5 text-soil" />
        <h2 className="font-display text-lg font-bold">Send your documents</h2>
      </div>
      {data.requests.map((w: any) => (
        <div key={w.key} className="space-y-1.5 rounded-xl bg-surface p-3.5">
          <label htmlFor={`file_${w.key}`} className="font-semibold">{w.label}</label>
          <input id={`file_${w.key}`} name={`file_${w.key}`} type="file" accept=".pdf,.png,.jpg,.jpeg" className="block w-full text-sm file:mr-3 file:rounded-full file:border-0 file:bg-leaf file:px-4 file:py-2 file:font-semibold file:text-white" />
          <p className="text-sm text-muted">
            {w.hint} Asked because: {w.because.toLowerCase()}.{" "}
            {w.key in (data.kinds ?? {}) && (
              <a className="font-semibold text-leaf underline-offset-2 hover:underline" href={`/api/apply/${id}/dummy/${w.key}.pdf`} target="_blank" rel="noopener">Get a dummy copy</a>
            )}
          </p>
        </div>
      ))}
      <p className="text-xs text-muted">A loan officer checks whatever you send. Sending nothing does not end your application.</p>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={busy}><Send /> Send</Button>
        <Button type="button" variant="outline" disabled={busy} onClick={() => send({ none: "1" })}>
          I do not have {data.requests.length === 1 ? "it" : "these"}
        </Button>
        {data.can_retry_sources && (
          <Button type="button" variant="ghost" disabled={busy} onClick={() => send({ retry: "1" })}><RefreshCw /> Read my records again</Button>
        )}
      </div>
    </form>
  );
}

function AskBox({ onAsk, busy }: { onAsk: (q: string) => Promise<void>; busy: boolean }) {
  const [q, setQ] = useState("");
  return (
    <form
      className="mt-8 flex gap-2"
      onSubmit={async (e) => {
        e.preventDefault();
        if (q.trim().length < 3) return;
        const t = q;
        setQ("");
        await onAsk(t);
      }}
    >
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about this loan, e.g. when does it need security?" aria-label="Ask a question" />
      <Button type="submit" variant="outline" disabled={busy || q.trim().length < 3}>Ask</Button>
    </form>
  );
}
