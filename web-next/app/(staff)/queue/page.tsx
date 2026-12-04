"use client";
import Link from "next/link";
import useSWR from "swr";
import { ChevronRight, Inbox } from "lucide-react";
import { PageHead } from "@/components/page-head";
import { fetcher } from "@/lib/api";
import { ago, inr } from "@/lib/format";
import { ProductIcon } from "@/lib/products";

export default function Queue() {
  const { data } = useSWR<any>("/api/queue", fetcher, { refreshInterval: 5000 });
  const rows: any[] = data?.rows ?? [];
  return (
    <div className="mx-auto max-w-6xl">
      <PageHead title="Needs you" lead="Cases the rules would not decide alone, oldest first. Each shows why it is here." />
      {data && rows.length === 0 && (
        <div className="flex flex-col items-center gap-3 rounded-2xl border border-dashed border-line bg-paper py-16 text-center">
          <Inbox className="size-8 text-muted" />
          <p className="font-semibold">Nothing is waiting for an underwriter.</p>
          <Link href="/" className="text-sm font-semibold text-leaf underline-offset-2 hover:underline">Back to the desk</Link>
        </div>
      )}
      <ul className="space-y-3">
        {rows.map((c) => (
          <li key={c.case_id}>
            <Link href={`/cases/${c.case_id}`} className="group grid gap-4 rounded-2xl border border-line bg-paper p-5 transition-colors hover:border-leaf sm:grid-cols-[1.2fr_2fr_auto] sm:items-center">
              <div className="flex items-center gap-3">
                <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-mustard-soft text-[#6b4f00]">
                  <ProductIcon product={c.product ?? "crop-loan"} className="size-5" />
                </span>
                <div className="min-w-0">
                  <p className="truncate font-semibold">{c.customer_name}</p>
                  <p className="text-sm text-muted num">{inr(c.requested_amount)}, waiting {ago(c.updated_at).replace(" ago", "")}</p>
                </div>
              </div>
              <ul className="space-y-1 text-sm">
                {c.reasons.slice(0, 3).map((r: string) => (
                  <li key={r} className="flex gap-2"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-mustard" />{r}</li>
                ))}
                {c.reasons.length > 3 && <li className="pl-3.5 text-muted">and {c.reasons.length - 3} more</li>}
              </ul>
              <div className="flex items-center gap-3 sm:justify-end">
                {c.score !== null && c.score !== undefined && (
                  <span className="text-right"><span className="block font-display text-2xl font-bold num">{c.score}</span><span className="text-xs text-muted">score</span></span>
                )}
                <ChevronRight className="size-5 text-muted transition-transform group-hover:translate-x-0.5" />
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
