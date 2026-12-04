"use client";
import { use, useEffect, useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { ArrowLeft, Check, Download, Link2, MessagesSquare, RefreshCw, ShieldCheck, ShieldX, X } from "lucide-react";
import { JourneyLine } from "@/components/journey-line";
import { StatusBadge } from "@/components/status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label, Textarea } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  ApplicantPanel, BusinessPanel, CreditReport, DocumentChecks, Facts, LimitPanel, OfferTerms, Scorecard, Section, TailoringPanel, WhyHere,
} from "@/components/case/panels";
import { fetcher, post } from "@/lib/api";
import { clock, inr } from "@/lib/format";
import { ProductIcon } from "@/lib/products";
import { cn } from "@/lib/utils";

const LANE = {
  green: { label: "Straight through", tone: "green" as const },
  amber: { label: "Needs a person", tone: "mustard" as const },
  decline: { label: "Declined by the rules", tone: "red" as const },
};

export default function CasePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data, mutate } = useSWR<any>(`/api/cases/${id}/live`, fetcher, {
    refreshInterval: (d: any) => (d && !d.resting ? 1000 : d?.with_applicant ? 5000 : 0),
  });
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function act(path: string, body?: Record<string, string>) {
    setBusy(true);
    setProblem(null);
    try {
      const next = await post(`/api/${path}`, body);
      setProblem(next.problem ?? null);
      await mutate(next, { revalidate: true });
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "That did not go through.");
    } finally {
      setBusy(false);
    }
  }

  if (!data) return <div className="mx-auto max-w-7xl"><div className="h-48 animate-pulse rounded-2xl bg-paper" /></div>;
  const c = data.case;
  const d = data.decision;
  const offer = data.state?.offer ?? d?.offer;
  const lane = d ? LANE[d.lane as keyof typeof LANE] : null;

  return (
    <div className="mx-auto max-w-7xl">
      <Link href="/queue" className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-ink"><ArrowLeft className="size-4" /> Needs you</Link>

      <header className="mt-4 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="flex items-start gap-4">
          <span className="grid size-14 shrink-0 place-items-center rounded-2xl bg-leaf-soft text-leaf">
            <ProductIcon product={c.product ?? "crop-loan"} className="size-7" />
          </span>
          <div>
            <h1 className="font-display text-3xl font-bold sm:text-4xl">{c.customer_name ?? c.customer_id}</h1>
            <p className="mt-1 text-muted">
              {data.product_name}: asked for <span className="font-semibold text-ink num">{inr(c.requested_amount)}</span> {c.purpose}
              {c.district ? ` in ${c.district}` : ""}
            </p>
            <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted">
              <span className="font-mono">{c.case_id}</span>
              <StatusBadge text={c.status_text} colour={data.colour} />
              {lane && <Badge tone={lane.tone}>{lane.label}</Badge>}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {data.applicant && <Button asChild variant="outline" size="sm"><Link href={`/apply/${c.case_id}`}><MessagesSquare /> Conversation</Link></Button>}
          <Button asChild variant="outline" size="sm"><a href={`/api/cases/${c.case_id}/audit.json`}><Download /> Audit trail</a></Button>
        </div>
      </header>

      <div className="mt-6 rounded-2xl border border-line bg-paper px-3 pt-4 pb-3">
        <JourneyLine stations={data.stations} />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0">
          <Tabs defaultValue="summary">
            <TabsList>
              <TabsTrigger value="summary">Summary</TabsTrigger>
              <TabsTrigger value="credit">Credit report</TabsTrigger>
              {data.business && <TabsTrigger value="business">GST and Udyam</TabsTrigger>}
              <TabsTrigger value="documents">Documents</TabsTrigger>
              <TabsTrigger value="facts">Facts by source</TabsTrigger>
              {data.memo_html && <TabsTrigger value="memo">Credit memo</TabsTrigger>}
              <TabsTrigger value="audit">Audit</TabsTrigger>
            </TabsList>

            <TabsContent value="summary" className="space-y-5">
              {!d && <Section title="Working"><p className="text-sm text-muted">The journey is gathering data. This page follows it.</p></Section>}
              <WhyHere decision={d} docChecks={data.doc_checks} requests={data.requests} supplied={data.supplied} />
              <ApplicantPanel applicant={data.applicant} caseId={c.case_id} />
              <div className="grid gap-5 lg:grid-cols-2">
                <Scorecard decision={d} />
                <div className="space-y-5">
                  <LimitPanel lines={data.limit_lines} limit={d?.limit} />
                  <OfferTerms offer={offer} title={data.state?.offer ? "Offer" : "Proposed terms"} />
                </div>
              </div>
              <TailoringPanel tailoring={data.tailoring} offer={offer} />
            </TabsContent>
            <TabsContent value="credit"><CreditReport cibil={data.cibil} /></TabsContent>
            {data.business && <TabsContent value="business"><BusinessPanel business={data.business} /></TabsContent>}
            <TabsContent value="documents">
              <DocumentChecks checks={data.doc_checks} documents={data.documents} onRestore={(doc) => act(`documents/${doc}/restore`)} />
            </TabsContent>
            <TabsContent value="facts"><Facts groups={data.facts} /></TabsContent>
            {data.memo_html && (
              <TabsContent value="memo">
                <Section title="Credit memo" aside="Drafted for the underwriter; it decides nothing">
                  <div className="memo space-y-3 text-[15px] leading-relaxed [&_h2]:mt-5 [&_h2]:font-display [&_h2]:text-lg [&_h2]:font-bold [&_h3]:mt-4 [&_h3]:font-bold [&_li]:ml-5 [&_li]:list-disc" dangerouslySetInnerHTML={{ __html: data.memo_html }} />
                </Section>
              </TabsContent>
            )}
            <TabsContent value="audit"><Audit data={data} /></TabsContent>
          </Tabs>
        </div>

        <aside className="space-y-5 xl:sticky xl:top-6 xl:self-start">
          <DecisionRail data={data} busy={busy} problem={problem} act={act} />
        </aside>
      </div>
    </div>
  );
}

function DecisionRail({ data, busy, problem, act }: { data: any; busy: boolean; problem: string | null; act: (p: string, b?: Record<string, string>) => Promise<void> }) {
  const d = data.decision;
  const id = data.case.case_id;
  const [amount, setAmount] = useState(String(data.review_default ?? ""));
  const [note, setNote] = useState("");
  useEffect(() => setAmount(String(data.review_default ?? "")), [data.review_default]);
  const reasons = (d?.reasons ?? []) as any[];

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-line bg-paper p-5">
        <h2 className="font-display text-lg font-bold">Decision</h2>
        {d ? (
          <>
            <div className="mt-3 flex items-end gap-3">
              <span className={cn("font-display text-5xl font-bold num", d.lane === "green" ? "text-leaf" : d.lane === "amber" ? "text-[#8a6500]" : "text-red")}>{d.score}</span>
              <span className="pb-2 text-sm text-muted">score out of 100</span>
            </div>
            <div className="relative mt-3 h-2 rounded-full bg-surface">
              <div className="absolute inset-y-0 left-0 rounded-l-full bg-red/25" style={{ width: `${d.bands.decline_below}%` }} />
              <div className="absolute inset-y-0 rounded-none bg-mustard/30" style={{ left: `${d.bands.decline_below}%`, width: `${d.bands.green_from - d.bands.decline_below}%` }} />
              <div className="absolute inset-y-0 right-0 rounded-r-full bg-leaf/25" style={{ left: `${d.bands.green_from}%` }} />
              <span className="absolute -top-1 h-4 w-1.5 -translate-x-1/2 rounded-full bg-ink" style={{ left: `${d.score}%` }} />
            </div>
            <p className="mt-1.5 flex justify-between text-[11px] text-muted num"><span>0</span><span>{d.bands.decline_below}</span><span>{d.bands.green_from}</span><span>100</span></p>
            <p className="mt-3 text-xs text-muted">Rule set {d.rule_set.id}</p>
          </>
        ) : (
          <p className="mt-2 text-sm text-muted">No decision yet.</p>
        )}

        {reasons.length > 0 && (
          <ul className="mt-4 space-y-2.5 border-t border-line pt-4">
            {reasons.map((r) => (
              <li key={r.code} className="text-sm">
                <div className="flex items-start gap-2">
                  <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", r.kind === "hard_stop" ? "bg-red" : r.kind === "referral" ? "bg-mustard" : "bg-line")} />
                  <div className="min-w-0">
                    <p className={cn(r.kind === "info" && "text-muted")}>{r.text}</p>
                    <p className="mt-0.5 flex flex-wrap gap-x-2 text-xs text-muted">
                      <span className="font-mono">{r.code}</span>
                      <Link href={`/policy?q=${encodeURIComponent(r.policy_ref)}`} className="inline-flex items-center gap-0.5 font-semibold text-leaf hover:underline"><Link2 className="size-3" />{r.policy_ref}</Link>
                    </p>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {data.waiting && (
        <section className="rounded-2xl border-2 border-mustard bg-paper p-5">
          <h2 className="font-display text-lg font-bold">Your decision</h2>
          {data.can_review ? (
            <form
              className="mt-4 space-y-4"
              onSubmit={(e) => {
                e.preventDefault();
                const action = ((e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement)?.value ?? "approve";
                act(`cases/${data.case.case_id}/review`, { action, amount, note });
              }}
            >
              <div className="space-y-1.5">
                <Label htmlFor="amount">Amount to approve</Label>
                <Input id="amount" value={amount} onChange={(e) => setAmount(e.target.value)} inputMode="numeric" className="num" />
                <p className="text-xs text-muted">Up to {inr(data.review_max)}: the ask or the eligible limit, whichever is lower.</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="note">Note for the record</Label>
                <Textarea id="note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="What you checked, and why. Needed to reject." />
              </div>
              {problem && <p role="alert" className="rounded-lg bg-red-soft px-3 py-2 text-sm text-red">{problem}</p>}
              <div className="flex gap-2">
                <Button type="submit" value="approve" className="flex-1" disabled={busy}><Check /> Approve</Button>
                <Button type="submit" value="reject" variant="outline" className="flex-1" disabled={busy}><X /> Reject</Button>
              </div>
              <p className="text-xs text-muted">Your name goes on the audit trail with this decision.</p>
            </form>
          ) : (
            <p className="mt-2 text-sm text-muted">You are signed in as a viewer. Only underwriters can decide a case.</p>
          )}
        </section>
      )}

      {data.with_applicant && (
        <section className="rounded-2xl bg-sky p-5 text-sm">
          <p className="font-semibold">With the applicant</p>
          <p className="mt-1">{data.case.status === "offer_made" ? "The offer is with the applicant to accept." : "The applicant has been asked for documents."}</p>
        </section>
      )}
      {data.case.status === "failed" && (
        <Button onClick={() => act(`cases/${id}/retry`)} disabled={busy} className="w-full"><RefreshCw /> Pick up where it stopped</Button>
      )}
      {problem && !data.waiting && <p role="alert" className="rounded-lg bg-red-soft px-3 py-2 text-sm text-red">{problem}</p>}
    </div>
  );
}

function Audit({ data }: { data: any }) {
  const [tools, setTools] = useState(false);
  const rows = (data.trail as any[]).filter((r) => tools || r.kind !== "tool.call");
  return (
    <div className="space-y-5">
      <Section
        title="Audit trail"
        aside={
          data.check?.ok ? (
            <Badge tone="green"><ShieldCheck className="size-3.5" /> Chain verified, {data.check.records} records</Badge>
          ) : (
            <Badge tone="red"><ShieldX className="size-3.5" /> Chain broken at {data.check?.broken_at}</Badge>
          )
        }
      >
        <p className="mb-3 text-sm text-muted">Each record carries a hash of the one before it, and the database refuses edits and deletions.</p>
        <label className="mb-3 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={tools} onChange={(e) => setTools(e.target.checked)} className="size-4 accent-[var(--color-leaf)]" /> Show tool calls
        </label>
        <div className="max-h-[560px] overflow-auto rounded-xl border border-line">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-surface text-left text-xs text-muted">
              <tr><th className="px-3 py-2">#</th><th className="px-3 py-2">Time</th><th className="px-3 py-2">Who</th><th className="px-3 py-2">What happened</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.seq} className="border-t border-line align-top">
                  <td className="px-3 py-2 text-muted num">{r.seq}</td>
                  <td className="px-3 py-2 num">{r.time}</td>
                  <td className="max-w-40 truncate px-3 py-2 text-muted" title={r.actor}>{r.actor}</td>
                  <td className="px-3 py-2">
                    <details>
                      <summary className="cursor-pointer"><span className="mr-2 rounded bg-surface px-1.5 py-0.5 text-xs font-semibold">{r.kind_text}</span>{r.summary}</summary>
                      <pre className="mt-2 max-h-60 overflow-auto rounded-lg bg-surface p-3 text-xs">{r.detail_text}</pre>
                    </details>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
      {data.bus_records && (
        <Section title="On the service bus" aside={`${data.bus_records.length} calls`}>
          <div className="max-h-80 overflow-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-muted"><tr><th className="pb-2">Time</th><th className="pb-2">Caller</th><th className="pb-2">Service</th><th className="pb-2 text-right">Status</th><th className="pb-2 text-right">ms</th></tr></thead>
              <tbody>
                {data.bus_records.map((b: any) => (
                  <tr key={b.message_id} className="border-t border-line">
                    <td className="py-1.5 num">{clock(b.ts)}</td>
                    <td className="py-1.5 text-muted">{b.consumer}</td>
                    <td className="py-1.5 font-mono text-xs">{b.service}</td>
                    <td className={cn("py-1.5 text-right num", b.status >= 400 && "font-semibold text-red")}>{b.status}</td>
                    <td className="py-1.5 text-right text-muted num">{b.ms}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}
    </div>
  );
}
