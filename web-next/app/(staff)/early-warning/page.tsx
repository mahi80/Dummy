"use client";
import Link from "next/link";
import useSWR from "swr";
import { CloudRain, Landmark, Leaf, ShieldAlert } from "lucide-react";
import { PageHead } from "@/components/page-head";
import { Section } from "@/components/case/panels";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { fetcher } from "@/lib/api";
import { day, inr } from "@/lib/format";

const ICON: Record<string, any> = { rainfall: CloudRain, crop_health: Leaf, bureau: ShieldAlert, bank_loans: Landmark };
const TONE: Record<string, "red" | "mustard" | "green"> = { high: "red", watch: "mustard", clear: "green" };
const WORD: Record<string, string> = { high: "Act now", watch: "Watch", clear: "Clear" };

export default function EarlyWarning() {
  const { data, mutate, isValidating } = useSWR<any>("/api/early-warning", fetcher);
  const rows: any[] = data?.rows ?? [];
  const t = data?.thresholds;
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHead
        title="Early warning"
        lead="Every loan paid out, checked against what has changed since: rainfall in the district, the crop on the borrower's own land seen from satellite, and the credit bureau. A loan with a signal is flagged on its case. Nothing here changes a loan; people decide."
      >
        <Button variant="outline" onClick={() => mutate()} disabled={isValidating}>{isValidating ? "Scanning…" : "Scan again"}</Button>
      </PageHead>
      {data?.problem && <p role="alert" className="rounded-xl bg-red-soft px-4 py-3 text-red">{data.problem}</p>}
      {data && !data.problem && (
        <p className="text-sm">
          {data.loans} loan{data.loans === 1 ? "" : "s"} scanned: <strong className="text-red">{data.high} to act on now</strong>, <strong>{data.watch} to watch</strong>.
          {t && <span className="text-muted"> Signals: rainfall under {t.rainfall_watch}% of normal (under {t.rainfall_high}% is urgent), a dry spell of {t.dry_spell_days} days or more, crop health under {t.crop_watch}% of normal (under {t.crop_high}% is urgent), late payments or a write-off at another lender, another loan with this bank falling behind.</span>}
        </p>
      )}
      {data && rows.length === 0 && !data.problem && <Section title="Nothing to scan"><p className="text-sm text-muted">No loan has been paid out yet.</p></Section>}
      <ul className="space-y-3">
        {rows.map((r) => (
          <li key={r.case_id} className="rounded-2xl border border-line bg-paper p-5">
            <div className="flex flex-wrap items-center gap-3">
              <Badge tone={TONE[r.severity]}>{WORD[r.severity]}</Badge>
              <Link href={`/cases/${r.case_id}`} className="font-semibold hover:text-leaf">{r.customer_name}</Link>
              <span className="text-sm text-muted">{r.product}, {r.district}, {inr(r.amount)}</span>
              <span className="ml-auto text-xs text-muted num">
                {r.rainfall_pct != null && <>rain {r.rainfall_pct}% of normal</>}{r.crop_pct != null && <>, crop {r.crop_pct}% of normal</>}
              </span>
            </div>
            {r.signals.length > 0 && (
              <ul className="mt-3 space-y-2">
                {r.signals.map((s: any) => {
                  const Icon = ICON[s.kind] ?? ShieldAlert;
                  return (
                    <li key={s.kind} className="flex gap-3 text-sm">
                      <Icon className={s.severity === "high" ? "mt-0.5 size-4 shrink-0 text-red" : "mt-0.5 size-4 shrink-0 text-[#6b4f00]"} />
                      <span><strong>{s.text}.</strong> <span className="text-muted">{s.action}.</span></span>
                    </li>
                  );
                })}
              </ul>
            )}
            {r.gaps.map((g: string) => <p key={g} className="mt-2 text-xs text-muted">{g}.</p>)}
            {r.first_due && <p className="mt-2 text-xs text-muted">First instalment due {day(r.first_due)}: none due yet, so none missed.</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}
