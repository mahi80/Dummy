"use client";
import Link from "next/link";
import useSWR from "swr";
import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { PageHead } from "@/components/page-head";
import { Section, Pairs } from "@/components/case/panels";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { fetcher } from "@/lib/api";
import { day, inr, inrShort } from "@/lib/format";

export default function PreApproved() {
  const { data, mutate } = useSWR<any>("/api/campaigns/pre-approval", fetcher);
  const [busy, setBusy] = useState(false);
  const offers: any[] = data?.offers ?? [];
  const excluded: any[] = data?.excluded ?? [];

  async function rerun() {
    setBusy(true);
    await mutate(await fetcher("/api/campaigns/pre-approval?fresh=1"), { revalidate: false });
    setBusy(false);
  }

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <PageHead
        title="Pre-approved offers"
        lead="Loans the bank can offer its own customers before they ask, worked out from what it already holds: the relationship, KYC, the savings account and loans with the bank. No bureau or registry is read until the customer takes the offer up and consents."
      >
        <Button variant="outline" onClick={rerun} disabled={busy}><RefreshCw /> {busy ? "Running…" : "Run the campaign again"}</Button>
      </PageHead>
      {data?.problem && <p role="alert" className="rounded-xl bg-red-soft px-4 py-3 text-red">{data.problem}</p>}
      {data && !data.problem && (
        <div className="grid gap-5 lg:grid-cols-3">
          <Section title="This run" aside={`as of ${day(data.as_of)}`}>
            <Pairs rows={[
              ["Customers looked at", String(data.customers)],
              ["Offers", String(offers.length)],
              ["Set aside", inrShort(data.total)],
              ["Taken up", String(data.taken_up)],
            ]} />
          </Section>
          <Section title="The policy" className="lg:col-span-2" aside="simulated">
            <ul className="grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
              <li>With the bank at least {data.policy.min_relationship_months} months</li>
              <li>Money in during {data.policy.min_active_months} of the last 12 months</li>
              <li>At least {inr(data.policy.min_credits)} in over 12 months</li>
              <li>Loans with the bank never more than {data.policy.max_dpd_with_bank} days late, none non-performing</li>
              <li>KYC verified and up to date; not high risk; not on the negative list</li>
              <li>Up to {Math.round(data.policy.share_of_credits * 100)}% of a year&rsquo;s money in, {inr(data.policy.floor)} to {inr(data.policy.cap)}</li>
              <li>Valid {data.policy.valid_days} days; the full checks run when it is taken up</li>
            </ul>
          </Section>
        </div>
      )}
      <Section title="Offers" aside={`${offers.length} customers`}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="text-left text-xs text-muted">
              <tr><th className="py-2 pr-3">Customer</th><th className="py-2 pr-3">District</th><th className="py-2 pr-3">Loan</th><th className="py-2 pr-3 text-right">Up to</th><th className="py-2 pr-3">Why</th><th className="py-2">Status</th></tr>
            </thead>
            <tbody>
              {offers.map((o) => (
                <tr key={o.offer_id} className="border-t border-line align-top">
                  <td className="py-2.5 pr-3"><p className="font-semibold">{o.name}</p><p className="font-mono text-xs text-muted">{o.offer_id}</p></td>
                  <td className="py-2.5 pr-3">{o.district}</td>
                  <td className="py-2.5 pr-3">{o.product_name}</td>
                  <td className="py-2.5 pr-3 text-right font-semibold num">{inr(o.amount)}</td>
                  <td className="py-2.5 pr-3 text-muted">{o.reasons.slice(0, 2).join("; ")}</td>
                  <td className="py-2.5">
                    {o.taken ? <Link href={`/cases/${o.taken.case_id}`}><Badge tone="green">Taken up</Badge></Link> : <Badge>Open</Badge>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
      <details className="rounded-2xl border border-line bg-paper p-5">
        <summary className="cursor-pointer font-semibold">No offer for {excluded.length} customers, and why</summary>
        <ul className="mt-3 space-y-2 text-sm">
          {excluded.map((x) => (
            <li key={x.customer_id} className="flex flex-wrap gap-x-3 border-t border-line pt-2">
              <span className="font-semibold">{x.name}</span><span className="text-muted">{x.district}</span>
              <span className="w-full text-muted sm:w-auto">{x.why_not.join("; ")}</span>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}
