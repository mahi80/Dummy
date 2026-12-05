"use client";
import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { Check, Copy, Download, FileText } from "lucide-react";
import { Brand, SimulationNote } from "@/components/shell/brand";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

type Person = {
  id: string;
  name: string;
  age: number;
  product_name: string;
  outcome: string;
  answers: [string, string][];
  documents: { kind: string; label: string }[];
};

const plain = async (url: string) => {
  const r = await fetch(url, { credentials: "same-origin" });
  if (!r.ok) throw new Error(`The demo kit is not available on this server yet (${r.status}).`);
  return r.json();
};

function CopyValue({ value }: { value: string }) {
  const [done, setDone] = useState(false);
  const raw = value.replace(" (or your own, to receive the documents)", "");
  return (
    <button
      type="button"
      onClick={() => navigator.clipboard?.writeText(raw).then(() => { setDone(true); setTimeout(() => setDone(false), 1200); })}
      className="inline-flex size-7 shrink-0 items-center justify-center rounded-md text-muted hover:bg-leaf-soft hover:text-leaf focus-visible:outline-2 focus-visible:outline-leaf"
      aria-label={`Copy ${raw}`}
    >
      {done ? <Check className="size-4" /> : <Copy className="size-4" />}
    </button>
  );
}

function PersonCard({ p }: { p: Person }) {
  const good = p.outcome.startsWith("Approved");
  return (
    <article className="flex flex-col rounded-xl border border-line bg-paper">
      <header className="border-b border-line px-5 py-4">
        <div className="flex items-baseline justify-between gap-3">
          <h2 className="font-display text-xl font-bold text-ink">{p.name}</h2>
          <span className="text-sm text-muted">{p.age} years</span>
        </div>
        <p className="mt-0.5 text-[15px] text-ink/80">{p.product_name}</p>
        <p className={cn("mt-2 inline-block rounded-md px-2 py-0.5 text-[13px] font-medium",
          good ? "bg-leaf-soft text-leaf-dark" : p.outcome.startsWith("Declined") ? "bg-red-soft text-red" : "bg-mustard-soft text-soil")}>
          {p.outcome}
        </p>
      </header>

      <dl className="divide-y divide-line/70 px-5 text-[14px]">
        {p.answers.map(([k, v]) => (
          <div key={k} className="flex items-center gap-3 py-1.5">
            <dt className="w-36 shrink-0 text-muted">{k}</dt>
            <dd className="min-w-0 flex-1 truncate font-medium text-ink" title={v}>{v}</dd>
            <CopyValue value={v} />
          </div>
        ))}
      </dl>

      <div className="mt-auto border-t border-line px-5 py-4">
        <ul className="space-y-1.5 text-[14px]">
          {p.documents.map((d) => (
            <li key={d.kind} className="flex items-center gap-2">
              <FileText className="size-4 shrink-0 text-leaf" />
              <a className="font-medium text-ink underline-offset-2 hover:underline" href={`/api/demo-kit/${p.id}/${d.kind}.pdf`} download>
                {d.label}
              </a>
              <a className="ml-auto text-[13px] text-muted underline-offset-2 hover:text-red hover:underline" href={`/api/demo-kit/${p.id}/${d.kind}.pdf?mistake=1`} download>
                with a mistake
              </a>
            </li>
          ))}
        </ul>
        <Button asChild variant="outline" className="mt-4 w-full">
          <a href={`/api/demo-kit/${p.id}.zip`} download>
            <Download className="size-4" /> Download {p.name.split(" ")[0]}&rsquo;s documents
          </a>
        </Button>
      </div>
    </article>
  );
}

export default function DemoKit() {
  const { data, error } = useSWR<{ people: Person[]; pre_approved?: any[] }>("/api/demo-kit", plain);
  return (
    <div className="min-h-dvh bg-surface">
      <header className="border-b border-line bg-paper">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-4">
          <Brand href="/login" />
          <Link href="/login" className="text-sm font-medium text-leaf underline-offset-4 hover:underline">Sign in</Link>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-5 py-10">
        <div className="flex flex-wrap items-end justify-between gap-6">
          <div className="max-w-2xl">
            <h1 className="font-display text-4xl font-bold tracking-tight text-ink">Demo kit</h1>
            <p className="mt-3 text-lg leading-relaxed text-muted">
              Pick a person, give the chat their answers in the order it asks, and upload their documents when it asks
              for them. Each document also comes with one detail changed, so you can see a check fail. Use your own email
              to receive the loan documents.
            </p>
          </div>
          <Button asChild size="lg">
            <a href="/api/demo-kit/all.zip" download>
              <Download className="size-4" /> Download everything (.zip)
            </a>
          </Button>
        </div>

        <div className="mt-8 grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {error ? (
            <p role="alert" className="rounded-xl bg-mustard-soft p-5 text-ink md:col-span-2 xl:col-span-3">
              {error.message} If the server was just updated, try again in a few minutes.
            </p>
          ) : data?.people?.map((p) => <PersonCard key={p.id} p={p} />) ??
            Array.from({ length: 6 }, (_, i) => <div key={i} className="h-[560px] animate-pulse rounded-xl bg-paper" />)}
        </div>

        {(data?.pre_approved?.length ?? 0) > 0 && (
          <section className="mt-12" aria-labelledby="pre-h">
            <h2 id="pre-h" className="font-display text-2xl font-bold text-ink">Existing customers with a pre-approved offer</h2>
            <p className="mt-2 max-w-3xl text-muted">
              These people already bank with the simulated bank. Sign in as an applicant, use &ldquo;Already bank with us?&rdquo; with
              their PAN and date of birth, and apply with the offer: most answers are filled in from the bank&rsquo;s records.
              Download their documents from the chat (&ldquo;Dummy copy&rdquo;).
            </p>
            <div className="mt-4 overflow-x-auto rounded-xl border border-line bg-paper">
              <table className="w-full min-w-[640px] text-sm">
                <thead className="text-left text-xs text-muted"><tr><th className="px-4 py-2">Name</th><th className="px-4 py-2">PAN</th><th className="px-4 py-2">Date of birth</th><th className="px-4 py-2">Offer</th><th className="px-4 py-2">What happens</th></tr></thead>
                <tbody>
                  {data!.pre_approved!.map((p) => (
                    <tr key={p.pan} className="border-t border-line">
                      <td className="px-4 py-2 font-semibold">{p.name}<span className="block text-xs font-normal text-muted">{p.district}</span></td>
                      <td className="px-4 py-2 font-mono">{p.pan}</td>
                      <td className="px-4 py-2 num">{p.dob}</td>
                      <td className="px-4 py-2 num">Up to ₹{p.amount.toLocaleString("en-IN")}</td>
                      <td className="px-4 py-2 text-muted">{p.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        <SimulationNote className="mt-12" />
      </main>
    </div>
  );
}
