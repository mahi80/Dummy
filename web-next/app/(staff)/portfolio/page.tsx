"use client";
import Link from "next/link";
import useSWR from "swr";
import { PageHead } from "@/components/page-head";
import { Section, Pairs } from "@/components/case/panels";
import { Badge } from "@/components/ui/badge";
import { fetcher } from "@/lib/api";
import { inr, inrShort } from "@/lib/format";
import { cn } from "@/lib/utils";

const pct = (v: number) => `${Math.round(v * 100)}%`;

/** A share of the book as a bar, with the limit or target marked on it. */
function Bar({ share, mark, tone = "leaf" }: { share: number; mark?: number | null; tone?: "leaf" | "mustard" | "red" }) {
  return (
    <div className="relative h-2.5 w-full rounded-full bg-surface">
      <div className={cn("h-full rounded-full", tone === "red" ? "bg-red" : tone === "mustard" ? "bg-mustard" : "bg-leaf")} style={{ width: `${Math.min(100, share * 100)}%` }} />
      {mark != null && <div className="absolute -top-1 h-4.5 w-0.5 bg-ink" style={{ left: `${Math.min(100, mark * 100)}%` }} title={`limit or target ${pct(mark)}`} />}
    </div>
  );
}

function Split({ title, rows }: { title: string; rows: any[] }) {
  return (
    <Section title={title}>
      {rows.length === 0 ? <p className="text-sm text-muted">No loans paid out yet.</p> : (
        <ul className="space-y-3">
          {rows.map((r) => (
            <li key={r.name}>
              <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
                <span className="font-semibold">{r.name}</span>
                <span className="num text-muted">{inrShort(r.amount)}, {r.loans} loan{r.loans === 1 ? "" : "s"}, <strong className="text-ink">{pct(r.share)}</strong></span>
              </div>
              <Bar share={r.share} mark={r.limit} tone={r.state === "breach" ? "red" : r.state === "near" ? "mustard" : "leaf"} />
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

export default function Portfolio() {
  const { data } = useSWR<any>("/api/portfolio", fetcher, { refreshInterval: 15000 });
  if (!data) return <div className="mx-auto h-40 max-w-7xl animate-pulse rounded-2xl bg-paper" />;
  const top = Math.max(1, ...data.funnel.map((f: any) => f.count));
  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <PageHead title="Portfolio" lead="What has been paid out, where it is concentrated, how it counts towards priority-sector lending, and where new lending can come from." />

      <div className="grid gap-5 lg:grid-cols-3">
        <Section title="The book">
          <Pairs rows={[["Loans paid out", String(data.book.loans)], ["Amount", inr(data.book.amount)], ["Average loan", inr(data.book.average)], ["Waiting for an underwriter", String(data.waiting)]]} />
        </Section>
        <Section title="Concentration" className="lg:col-span-2" aside={`limits: sector ${pct(data.limits.values.sector)}, district ${pct(data.limits.values.district)}, product ${pct(data.limits.values.product)}`}>
          {!data.limits.judged ? (
            <p className="text-sm text-muted">Fewer than {data.limits.min_loans} loans paid out: too few to judge concentration. The limits are marked on the bars below.</p>
          ) : data.limits.alerts.length === 0 ? (
            <p className="text-sm">Every sector, district and product is within its limit.</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {data.limits.alerts.map((a: any) => (
                <li key={a.dimension + a.name} className="flex flex-wrap items-center gap-2">
                  <Badge tone={a.state === "breach" ? "red" : "mustard"}>{a.state === "breach" ? "Over the limit" : "Close to the limit"}</Badge>
                  <span><strong>{a.name}</strong> ({a.dimension}) is {pct(a.share)} of the book; the limit is {pct(a.limit)}.</span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Split title="By sector" rows={data.by.sector} />
        <Split title="By district" rows={data.by.district} />
        <Split title="By product" rows={data.by.product} />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Section title="Priority-sector lending" aside="share of this book, against simulated targets">
          <ul className="space-y-3">
            {data.psl.map((p: any) => (
              <li key={p.name}>
                <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
                  <span className="font-semibold">{p.name}</span>
                  <span className="num text-muted"><strong className="text-ink">{pct(p.share)}</strong>{p.target != null && <> (target {pct(p.target)})</>}</span>
                </div>
                <Bar share={p.share} mark={p.target} tone={p.target != null && p.share < p.target ? "mustard" : "leaf"} />
              </li>
            ))}
          </ul>
          <p className="mt-4 text-xs text-muted">Real targets are measured on the bank&rsquo;s whole adjusted net bank credit, so this shows direction, not compliance.</p>
        </Section>
        <Section title="From first question to the money" aside="applications made in the chat">
          <ul className="space-y-2.5">
            {data.funnel.map((f: any) => (
              <li key={f.step} className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 text-sm">
                <span>{f.step}</span><span className="font-semibold num">{f.count}</span>
                <div className="col-span-2 h-2.5 rounded-full bg-surface"><div className="h-full rounded-full bg-sky-dark" style={{ width: `${(f.count / top) * 100}%` }} /></div>
              </li>
            ))}
          </ul>
          {data.stopped.length > 0 && (
            <p className="mt-4 text-sm text-muted">Unfinished: {data.stopped.map((s: any) => `${s.count} at ${s.stage.toLowerCase()}`).join(", ")}.</p>
          )}
          <p className="mt-2 text-sm text-muted">Decided: {data.lanes.green} straight through, {data.lanes.amber} to an underwriter, {data.lanes.decline} declined.</p>
          {data.funnel_by_sector?.length > 0 && (
            <table className="mt-4 w-full text-sm">
              <thead className="text-left text-xs text-muted"><tr><th className="py-1.5 pr-2">By sector</th><th className="py-1.5 pr-2 text-right">Started</th><th className="py-1.5 pr-2 text-right">Sent</th><th className="py-1.5 pr-2 text-right">Offer</th><th className="py-1.5 text-right">Paid</th></tr></thead>
              <tbody>
                {data.funnel_by_sector.map((r: any) => (
                  <tr key={r.sector} className="border-t border-line">
                    <td className="py-1.5 pr-2 font-semibold">{r.sector}</td>
                    <td className="py-1.5 pr-2 text-right num">{r.started}</td>
                    <td className="py-1.5 pr-2 text-right num">{r.sent}</td>
                    <td className="py-1.5 pr-2 text-right num">{r.offer}</td>
                    <td className="py-1.5 text-right num">{r.paid}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Section>
      </div>

      <Section title="Where new lending can come from">
        <div className="grid gap-6 lg:grid-cols-[1fr_2fr]">
          <div className="space-y-3 text-sm">
            <p><strong className="font-display text-2xl num">{data.opportunities.pre_approved_open}</strong> pre-approved offers not yet taken up, worth up to <strong>{inrShort(data.opportunities.pre_approved_amount)}</strong>. <Link className="font-semibold text-leaf underline-offset-2 hover:underline" href="/pre-approved">See them</Link></p>
            <p><strong className="font-display text-2xl num">{data.opportunities.abandoned}</strong> applications started in the chat and not finished.</p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-muted"><tr><th className="py-1.5 pr-3">District</th><th className="py-1.5 pr-3 text-right">Customers</th><th className="py-1.5 pr-3 text-right">Loans paid out</th><th className="py-1.5 text-right">Loans per customer</th></tr></thead>
              <tbody>
                {data.opportunities.reach.map((r: any) => (
                  <tr key={r.district} className="border-t border-line">
                    <td className="py-1.5 pr-3 font-semibold">{r.district}</td>
                    <td className="py-1.5 pr-3 text-right num">{r.customers}</td>
                    <td className="py-1.5 pr-3 text-right num">{r.loans}</td>
                    <td className="py-1.5 text-right num">{pct(r.penetration)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-2 text-xs text-muted">Districts where the bank has customers but has paid out few loans are the first place to look.</p>
          </div>
        </div>
      </Section>
    </div>
  );
}
