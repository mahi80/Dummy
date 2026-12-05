"use client";
import useSWR from "swr";
import { PageHead } from "@/components/page-head";
import { Section } from "@/components/case/panels";
import { Badge } from "@/components/ui/badge";
import { fetcher } from "@/lib/api";

const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);

function Groups({ title, rows }: { title: string; rows: any[] }) {
  return (
    <Section title={title}>
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-muted"><tr><th className="py-1.5 pr-2">Group</th><th className="py-1.5 pr-2 text-right">Decided</th><th className="py-1.5 pr-2 text-right">Approved</th><th className="py-1.5 text-right">Against the best</th></tr></thead>
        <tbody>
          {rows.map((g) => (
            <tr key={g.group} className="border-t border-line">
              <td className="py-1.5 pr-2 font-semibold">{g.group}</td>
              <td className="py-1.5 pr-2 text-right num">{g.decisions}</td>
              <td className="py-1.5 pr-2 text-right num">{pct(g.rate)}</td>
              <td className="py-1.5 text-right">
                {g.state === "flag" ? <Badge tone="red">{pct(g.ratio)}</Badge> : g.state === "ok" ? <span className="num">{pct(g.ratio)}</span> : <span className="text-xs text-muted">{g.state}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Section>
  );
}

export default function ModelRisk() {
  const { data } = useSWR<any>("/api/model-risk", fetcher, { refreshInterval: 20000 });
  if (!data) return <div className="mx-auto h-40 max-w-7xl animate-pulse rounded-2xl bg-paper" />;
  const f = data.fairness;
  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <PageHead title="Model risk" lead="Are the decisions fair, and how are the rules doing? Approval rates by group, and for each rule set how files were decided, which reasons fire most, how often people overturn a referral, and how the loans approved are doing." />
      <p className="max-w-4xl text-sm text-muted">
        {data.note} A group is flagged when its approval rate is under {pct(f.threshold)} of the best group&rsquo;s, once it has {f.min_group} decisions or more. {data.decisions} decisions so far.
      </p>
      <div className="grid gap-5 lg:grid-cols-3">
        <Groups title="By gender" rows={f.gender} />
        <Groups title="By age" rows={f.age} />
        <Groups title="By district" rows={f.district} />
      </div>
      <Section title="How the rules perform">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-sm">
            <thead className="text-left text-xs text-muted">
              <tr><th className="py-2 pr-3">Rule set</th><th className="py-2 pr-3 text-right">Decided</th><th className="py-2 pr-3 text-right">Straight through</th><th className="py-2 pr-3 text-right">To a person</th><th className="py-2 pr-3 text-right">Declined</th><th className="py-2 pr-3 text-right">Referrals approved by people</th><th className="py-2 pr-3 text-right">Paid, with early warnings</th><th className="py-2">Reasons that fire most</th></tr>
            </thead>
            <tbody>
              {data.performance.map((p: any) => (
                <tr key={p.rule_set} className="border-t border-line align-top">
                  <td className="py-2 pr-3 font-mono text-xs font-semibold">{p.rule_set}</td>
                  <td className="py-2 pr-3 text-right num">{p.decisions}</td>
                  <td className="py-2 pr-3 text-right num">{p.green} ({pct(p.straight_through)})</td>
                  <td className="py-2 pr-3 text-right num">{p.amber}</td>
                  <td className="py-2 pr-3 text-right num">{p.decline}</td>
                  <td className="py-2 pr-3 text-right num">{p.overturned} of {p.reviewed}{p.amount_changed ? `, ${p.amount_changed} with a new amount` : ""}</td>
                  <td className="py-2 pr-3 text-right num">{p.warned} of {p.paid}</td>
                  <td className="py-2 text-muted">{p.top_reasons.map((r: any) => `${r.reason} (${r.count})`).join("; ") || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-muted">Many referrals approved by people means a rule may be stricter than it needs to be; many early warnings on loans the rules approved means one may be too loose.</p>
      </Section>
    </div>
  );
}
