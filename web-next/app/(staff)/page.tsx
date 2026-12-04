"use client";
import Link from "next/link";
import useSWR from "swr";
import { useState } from "react";
import { PlayCircle, Rocket, ServerCrash } from "lucide-react";
import { JourneyLine } from "@/components/journey-line";
import { PageHead } from "@/components/page-head";
import { Button } from "@/components/ui/button";
import { fetcher, post } from "@/lib/api";
import { ago, inr } from "@/lib/format";
import { ProductIcon } from "@/lib/products";
import { cn } from "@/lib/utils";

const COLUMN: Record<string, { stripe: string; head: string; badge: string }> = {
  in_flight: { stripe: "border-l-sky-dark", head: "text-sky-dark", badge: "bg-sky text-sky-dark" },
  needs_you: { stripe: "border-l-mustard", head: "text-[#6b4f00]", badge: "bg-mustard text-ink" },
  paid: { stripe: "border-l-leaf", head: "text-leaf", badge: "bg-leaf-soft text-leaf-dark" },
  stopped: { stripe: "border-l-red", head: "text-red", badge: "bg-red-soft text-red" },
};

export default function Desk() {
  const { data, mutate } = useSWR<any>("/api/desk", fetcher, { refreshInterval: (d: any) => (d?.busy ? 1500 : 6000) });
  const [busy, setBusy] = useState<string | null>(null);

  async function run(path: string, body?: Record<string, string>, key = path) {
    setBusy(key);
    try {
      const res = await post(path, body);
      if (res.redirect && res.redirect !== "/") window.location.href = res.redirect;
      else await mutate();
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="mx-auto max-w-7xl">
      <PageHead title="Applications" lead={data?.headline ? data.headline.replace(/\.?$/, ".") : "Every case the journey has seen, by where it is now."}>
        <Button onClick={() => run("/api/cases/batch")} disabled={!!busy || data?.bus_down}>
          <Rocket /> Send all nine scripted applicants
        </Button>
      </PageHead>

      {data?.bus_down && (
        <p className="mb-6 flex items-center gap-2 rounded-xl bg-red-soft px-4 py-3 text-sm text-red">
          <ServerCrash className="size-4" /> The service bus is not answering, so new applications cannot be started.
        </p>
      )}

      <details className="group mb-8 rounded-2xl border border-line bg-paper">
        <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-4 font-semibold">
          <PlayCircle className="size-5 text-leaf" /> Start one scripted applicant
          <span className="ml-1 text-sm font-normal text-muted">each shows one path through the journey</span>
        </summary>
        <ul className="grid gap-2 px-5 pb-5 sm:grid-cols-2 lg:grid-cols-3">
          {(data?.scripted ?? []).map((p: any) => (
            <li key={p.persona}>
              <button
                onClick={() => run("/api/cases", { persona: p.persona }, p.persona)}
                disabled={!!busy}
                className="w-full rounded-xl border border-line px-4 py-3 text-left transition-colors hover:border-leaf hover:bg-leaf-soft/50 disabled:opacity-60"
              >
                <span className="block font-semibold">{p.name}</span>
                <span className="block text-sm text-muted">{p.note}</span>
              </button>
            </li>
          ))}
        </ul>
      </details>

      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-4">
        {(data?.columns ?? []).map((col: any) => {
          const style = COLUMN[col.key] ?? COLUMN.in_flight;
          return (
            <section key={col.key} aria-labelledby={`col-${col.key}`} className="min-w-0">
              <div className="mb-3 flex items-center justify-between border-b-2 border-line pb-2">
                <h2 id={`col-${col.key}`} className={cn("font-display text-lg font-bold", style.head)}>{col.name}</h2>
                <span className={cn("rounded-full px-2.5 text-sm font-bold num", style.badge)}>{col.cases.length}</span>
              </div>
              {col.cases.length === 0 ? (
                <p className="rounded-xl border border-dashed border-line px-4 py-6 text-center text-sm text-muted">Nothing here.</p>
              ) : (
                <ul className="space-y-2.5">
                  {col.cases.map((c: any) => (
                    <li key={c.case_id}>
                      <Link
                        href={`/cases/${c.case_id}`}
                        className={cn("block rounded-xl border border-l-4 border-line bg-paper p-3.5 transition-shadow hover:shadow-[0_4px_14px_rgba(16,38,26,0.08)]", style.stripe)}
                      >
                        <div className="flex items-center gap-2">
                          <ProductIcon product={c.product ?? "crop-loan"} className="size-4 shrink-0 text-muted" />
                          <span className="truncate font-semibold">{c.customer_name ?? c.customer_id}</span>
                        </div>
                        <p className="mt-1 truncate text-sm text-muted num">{inr(c.requested_amount)} {c.purpose}</p>
                        <div className="mt-2.5"><JourneyLine stations={c.stations} compact /></div>
                        <div className="mt-2.5 flex items-center justify-between gap-2 text-xs">
                          <span className="font-semibold">{c.status_text}{c.amount ? `, ${inr(c.amount)}` : ""}</span>
                          <span className="shrink-0 text-muted">{ago(c.updated_at)}</span>
                        </div>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}
