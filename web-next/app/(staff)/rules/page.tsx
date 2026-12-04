"use client";
import Link from "next/link";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import useSWR from "swr";
import { Database } from "lucide-react";
import { PageHead } from "@/components/page-head";
import { Section } from "@/components/case/panels";
import { Badge } from "@/components/ui/badge";
import { fetcher } from "@/lib/api";
import { day, inrShort } from "@/lib/format";
import { ProductIcon, toneFor } from "@/lib/products";
import { cn } from "@/lib/utils";

const TINT = { green: "bg-leaf-soft text-leaf", soil: "bg-soil-soft text-soil", sky: "bg-sky text-sky-dark", mustard: "bg-mustard-soft text-[#6b4f00]" };

function Rules() {
  const product = useSearchParams().get("product") ?? "crop-loan";
  const { data } = useSWR<any>(`/api/rules?product=${encodeURIComponent(product)}`, fetcher);
  const rs = data?.rule_set;
  return (
    <div className="mx-auto max-w-7xl">
      <PageHead title="Products and rules" lead="Each product is one rule set in the store: what it lends for, how its limit and repayments are worked out, and the rules that decide it. Change the stored document and the next case is decided under it." />
      {data && <p className="mb-6 flex items-center gap-2 text-sm text-muted"><Database className="size-4" /> {data.source}</p>}

      <ul className="mb-10 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {(data?.catalogue ?? []).map((item: any) => {
          const o = item.offering ?? {};
          const active = item.product === data.product;
          return (
            <li key={item.product}>
              <Link href={`/rules?product=${item.product}`} className={cn("flex h-full gap-3 rounded-2xl border-2 bg-paper p-4 transition-colors", active ? "border-leaf" : "border-line hover:border-leaf/50")}>
                <span className={cn("grid size-11 shrink-0 place-items-center rounded-xl", TINT[toneFor(item.product)])}><ProductIcon product={item.product} className="size-5" /></span>
                <span className="min-w-0">
                  <span className="block font-display font-bold leading-tight">{o.name ?? item.product}</span>
                  <span className="mt-1 block text-sm text-muted">{inrShort(o.amount_min)} to {inrShort(o.amount_max)}, limit by {String(item.limit?.method ?? "").replaceAll("_", " ")}</span>
                </span>
              </Link>
            </li>
          );
        })}
      </ul>

      {rs && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-display text-2xl font-bold">{rs.title}</h2>
            <Badge tone="green">version {rs.version}, {rs.status}</Badge>
            <span className="text-sm text-muted">approved by {rs.approved_by}, from {day(rs.effective_from)}</span>
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <Section title="What the chat asks and checks">
              <ul className="space-y-1.5 text-sm">
                {(rs.offering?.fields ?? []).map((f: any) => <li key={f.key}><span className="font-semibold">{f.ask}</span> <span className="text-muted">({f.type})</span></li>)}
              </ul>
              <p className="mt-4 text-sm"><span className="font-semibold">Documents up front: </span>{(rs.offering?.upfront_documents ?? []).map((d: string) => d.replaceAll("_", " ")).join(", ")}</p>
              <p className="mt-1 text-sm"><span className="font-semibold">Consents: </span>{(rs.offering?.consents ?? []).join(", ")}</p>
              <p className="mt-1 text-sm"><span className="font-semibold">Data read: </span>{(rs.offering?.data_needs ?? []).join(", ")}</p>
            </Section>
            <Section title="Limit and repayment">
              <p className="text-sm"><span className="font-semibold">Limit method: </span>{String(rs.limit?.method).replaceAll("_", " ")} <Badge className="ml-1">{rs.limit?.policy_ref}</Badge></p>
              <ul className="mt-3 space-y-1.5 text-sm">
                {(rs.repayment?.options ?? []).map((o: any, i: number) => (
                  <li key={i}>{o.plan.replaceAll("_", " ")}{o.every_months ? ` every ${o.every_months} month${o.every_months > 1 ? "s" : ""}` : ""}, when income is {o.when} <Badge className="ml-1">{o.policy_ref}</Badge></li>
                ))}
              </ul>
              <h3 className="mt-5 text-sm font-bold">Pricing</h3>
              <table className="mt-2 w-full text-sm"><tbody>
                {rs.pricing.map((p: any, i: number) => <tr key={i} className="border-t border-line"><td className="py-1.5 font-mono text-xs">{p.when_text}</td><td className="py-1.5 text-right font-semibold num">{p.annual_rate_pct}%</td></tr>)}
              </tbody></table>
            </Section>
          </div>

          <RuleTable title="Hard stops: the rules decline" rules={rs.hard_stops} tone="red" />
          <RuleTable title="Referrals: a person decides" rules={rs.referrals} tone="mustard" />

          <Section title="Scorecard" aside="Each factor earns the points of its first matching band">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-sm">
                <thead className="text-left text-xs text-muted"><tr><th className="pb-2">Factor</th><th className="pb-2">Most</th><th className="pb-2">Bands</th></tr></thead>
                <tbody>
                  {rs.scorecard.map((f: any) => (
                    <tr key={f.id} className="border-t border-line align-top">
                      <td className="py-2 pr-3 font-semibold">{f.label}</td>
                      <td className="py-2 pr-3 num">{f.max}</td>
                      <td className="py-2"><span className="flex flex-wrap gap-1.5">{f.bins.map((b: any, i: number) => <span key={i} className="rounded-md bg-surface px-2 py-0.5 text-xs">{b.test}: <b className="num">{b.points}</b></span>)}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>

          {data.versions?.length > 1 && (
            <Section title="Stored versions">
              <ul className="space-y-1 text-sm">{data.versions.map((v: any) => <li key={v._id}><span className="font-mono">{v._id}</span>, {v.status}</li>)}</ul>
            </Section>
          )}
        </div>
      )}
    </div>
  );
}

function RuleTable({ title, rules, tone }: { title: string; rules: any[]; tone: "red" | "mustard" }) {
  return (
    <Section title={title} aside={`${rules.length} rules`}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] text-sm">
          <thead className="text-left text-xs text-muted"><tr><th className="pb-2">Rule</th><th className="pb-2">Why</th><th className="pb-2">When</th><th className="pb-2">Policy</th></tr></thead>
          <tbody>
            {rules.map((r) => (
              <tr key={r.id} className="border-t border-line align-top">
                <td className="py-2 pr-3"><Badge tone={tone} className="font-mono">{r.id}</Badge></td>
                <td className="py-2 pr-3">{r.text}</td>
                <td className="py-2 pr-3 font-mono text-xs text-muted">{r.when_text}</td>
                <td className="py-2"><Link className="font-semibold text-leaf hover:underline" href={`/policy?q=${encodeURIComponent(r.policy_ref)}`}>{r.policy_ref}</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

export default function RulesPage() {
  return <Suspense><Rules /></Suspense>;
}
