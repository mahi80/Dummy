"use client";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { FileText, Search } from "lucide-react";
import { PageHead } from "@/components/page-head";
import { Section } from "@/components/case/panels";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { fetcher } from "@/lib/api";

function Policy() {
  const params = useSearchParams();
  const router = useRouter();
  const q = params.get("q") ?? "";
  const [text, setText] = useState(q);
  useEffect(() => setText(q), [q]);
  const { data } = useSWR<any>(`/api/policy?q=${encodeURIComponent(q)}`, fetcher);
  return (
    <div className="mx-auto max-w-5xl">
      <PageHead title="Policy library" lead="The simulated credit policies, split into clauses and indexed for search. Every reason on a case names the clause behind it." />
      <form className="mb-8 flex gap-2" onSubmit={(e) => { e.preventDefault(); router.push(`/policy?q=${encodeURIComponent(text)}`); }}>
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search, e.g. collateral, GST turnover or MS-2.5" aria-label="Search the policy" />
        <Button type="submit"><Search /> Search</Button>
      </form>
      {q.length >= 3 && (
        <Section title={`Closest clauses to “${q}”`} className="mb-8">
          {(data?.hits ?? []).length === 0 ? <p className="text-sm text-muted">Nothing close enough.</p> : (
            <ul className="space-y-3">
              {data.hits.map((h: any, i: number) => (
                <li key={i} className="rounded-xl bg-surface p-4">
                  <p className="text-xs font-semibold text-muted">{h.heading}, {h.title}, page {h.page}, similarity {h.score.toFixed(2)}</p>
                  <p className="mt-1.5">{h.content}</p>
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}
      <Section title="Documents" aside={data ? `${data.passages} passages, ${data.embedder} embeddings in ${data.backend}` : undefined}>
        <ul className="divide-y divide-line">
          {(data?.library ?? []).map((d: any) => (
            <li key={d.doc_id} className="flex items-center gap-3 py-3">
              <FileText className="size-5 text-leaf" />
              <a className="font-semibold hover:underline" href={`/documents/${d.doc_id}`} target="_blank" rel="noopener">{d.title}</a>
              <span className="ml-auto text-sm text-muted">{d.pages} page{d.pages === 1 ? "" : "s"}</span>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}

export default function PolicyPage() {
  return <Suspense><Policy /></Suspense>;
}
