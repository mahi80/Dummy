"use client";
import Link from "next/link";
import useSWR from "swr";
import { ArrowRight, ChevronRight, FileText, Info, Plus } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PreApprovedCheck } from "@/components/pre-approved";
import { StatusBadge } from "@/components/status";
import { fetcher, post } from "@/lib/api";
import { ago, inr, inrShort } from "@/lib/format";
import { ProductIcon, toneFor } from "@/lib/products";
import { cn } from "@/lib/utils";

const TINT = { green: "bg-leaf-soft text-leaf", soil: "bg-soil-soft text-soil", sky: "bg-sky text-sky-dark", mustard: "bg-mustard-soft text-[#6b4f00]" };

const DEMO_PANS = [
  ["BBBPB2222B", "Clean file, CIBIL 745: an offer in seconds"],
  ["AAAPA1111A", "Excellent record: the best rate"],
  ["CCCPC3333C", "Borderline: goes to a loan officer"],
  ["DDDPD4444D", "New to credit: no CIBIL history"],
  ["JJJPJ9999J", "Steady monthly income: monthly instalments, or a cash credit for a shop"],
  ["KKKPK1234K", "A business with weak GST returns and no Udyam"],
  ["GGGPG7777G", "Declined: a loan written off elsewhere"],
];

export default function ApplicantHome() {
  const { data } = useSWR<any>("/api/apply", fetcher, { refreshInterval: 8000 });
  const [busy, setBusy] = useState(false);
  const first = data?.user?.name?.split(" ")[0] ?? "";

  async function start() {
    setBusy(true);
    const res = await post("/api/apply/new");
    window.location.href = res.redirect;
  }

  return (
    <div className="mx-auto max-w-5xl space-y-12 px-4 py-8 sm:px-6 sm:py-12">
      <section className="overflow-hidden rounded-3xl bg-leaf-dark text-white">
        <div className="grid gap-8 p-6 sm:p-10 md:grid-cols-[1.4fr_1fr] md:items-end">
          <div>
            <p className="font-display text-lg text-mustard">Namaste{first && `, ${first}`}</p>
            <h1 className="mt-2 font-display text-4xl font-bold leading-[1.05] sm:text-5xl">What would you like to grow this season?</h1>
            <p className="mt-4 max-w-lg text-white/80">
              Tell the assistant what you do and what the money is for. It suggests the loan that fits, asks for a few documents and
              tells you within minutes. It takes about five minutes.
            </p>
          </div>
          <div className="flex flex-col gap-3 md:items-end">
            <Button size="lg" variant="mustard" onClick={start} disabled={busy} className="w-full md:w-auto">
              <Plus /> Start a new application
            </Button>
            <p className="text-sm text-white/70">No paperwork to fill in. Dummy documents are offered for the demo.</p>
          </div>
        </div>
        <div aria-hidden className="h-2.5 bg-[repeating-linear-gradient(100deg,#e9b308_0_14px,#2f8a52_14px_18px)]" />
      </section>

      <PreApprovedCheck />

      <section aria-labelledby="mine-h" className="space-y-4">
        <h2 id="mine-h" className="font-display text-2xl font-bold">Your applications</h2>
        {!data ? (
          <div className="h-20 animate-pulse rounded-2xl bg-paper" />
        ) : data.mine.length === 0 ? (
          <Card className="flex items-center gap-4 border-dashed p-6 text-muted">
            <FileText className="size-6" /> Nothing yet. Start one above and it will show here.
          </Card>
        ) : (
          <ul className="grid gap-3">
            {data.mine.map((c: any) => (
              <li key={c.case_id}>
                <Link href={`/apply/${c.case_id}`} className="group flex items-center gap-4 rounded-2xl border border-line bg-paper p-4 transition-colors hover:border-leaf">
                  <span className={cn("grid size-11 shrink-0 place-items-center rounded-xl", TINT[toneFor(c.product)])}>
                    <ProductIcon product={c.product} className="size-5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold">{c.product ? data.names[c.product] ?? c.product : "New application"}</p>
                    <p className="text-sm text-muted">
                      {c.requested_amount ? inr(c.requested_amount) : "Not sent yet"}, updated {ago(c.updated_at)}
                    </p>
                  </div>
                  <StatusBadge text={c.status_text} colour={c.colour} />
                  <ChevronRight className="size-5 text-muted transition-transform group-hover:translate-x-0.5" />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="products-h" className="space-y-4">
        <h2 id="products-h" className="font-display text-2xl font-bold">Loans the bank offers</h2>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {(data?.catalogue ?? []).map((p: any) => (
            <li key={p.product} className="flex flex-col gap-3 rounded-2xl border border-line bg-paper p-5">
              <span className={cn("grid size-11 place-items-center rounded-xl", TINT[toneFor(p.product)])}>
                <ProductIcon product={p.product} className="size-5" />
              </span>
              <h3 className="font-display text-lg font-bold leading-tight">{p.name}</h3>
              <p className="text-sm text-muted">{p.tagline}.</p>
              <p className="mt-auto text-sm font-semibold num">{inrShort(p.amount_min)} to {inrShort(p.amount_max)}</p>
            </li>
          ))}
        </ul>
      </section>

      <details className="group rounded-2xl border border-line bg-paper p-5">
        <summary className="flex cursor-pointer list-none items-center gap-3 font-semibold">
          <Info className="size-5 text-leaf" /> Demo PANs: try a different credit story
          <ArrowRight className="ml-auto size-4 transition-transform group-open:rotate-90" />
        </summary>
        <table className="mt-4 w-full text-sm">
          <tbody>
            {DEMO_PANS.map(([pan, story]) => (
              <tr key={pan} className="border-t border-line">
                <td className="py-2 pr-4 font-mono font-semibold">{pan}</td>
                <td className="py-2 text-muted">{story}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-3 text-xs text-muted">Any other PAN in the same format gets a made-up but consistent credit history.</p>
      </details>
    </div>
  );
}
