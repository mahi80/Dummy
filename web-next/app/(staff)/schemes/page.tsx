"use client";
import useSWR from "swr";
import { useState } from "react";
import { Lightbulb, Plus } from "lucide-react";
import { PageHead } from "@/components/page-head";
import { Section } from "@/components/case/panels";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { fetcher, post } from "@/lib/api";
import { day } from "@/lib/format";

const TONE: Record<string, "green" | "mustard" | "neutral"> = { active: "green", draft: "mustard", retired: "neutral" };

export default function Schemes() {
  const { data, mutate } = useSWR<any>("/api/schemes", fetcher);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState<Record<string, string>>({ name: "", base_product: "crop-loan", rate_discount_pct: "0.5", processing_fee_pct: "", valid_days: "90", crops: "", why: "" });
  const [districts, setDistricts] = useState<string[]>([]);
  const [insurance, setInsurance] = useState(false);

  async function act(url: string, body?: Record<string, string> | FormData) {
    setBusy(true);
    try {
      await mutate(await post(url, body), { revalidate: false });
    } finally {
      setBusy(false);
    }
  }

  async function create(e: React.FormEvent) {
    e.preventDefault();
    const fd = new FormData();
    Object.entries(form).forEach(([k, v]) => fd.append(k, v));
    districts.forEach((d) => fd.append("districts", d));
    if (insurance) fd.append("insurance_required", "1");
    await act("/api/schemes", fd);
  }

  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHead
        title="Schemes"
        lead="Variants of a product for a place or a need: a lower rate, no processing fee, crop insurance as a condition. The scorecard, limits and hard stops stay the product's own. A scheme is drafted by one person and goes live only when a colleague approves it."
      />
      {data?.problem && <p role="alert" className="rounded-xl bg-red-soft px-4 py-3 text-red">{data.problem}</p>}

      <Section title="Suggested from the data" aside="rainfall, the book and pre-approved offers">
        {!data ? <div className="h-16 animate-pulse rounded-xl bg-surface" /> : data.suggestions.length === 0 ? (
          <p className="text-sm text-muted">Nothing to suggest right now.</p>
        ) : (
          <ul className="grid gap-4 md:grid-cols-2">
            {data.suggestions.map((x: any) => (
              <li key={x.name} className="flex flex-col gap-2 rounded-xl border border-line p-4">
                <p className="flex items-center gap-2 font-semibold"><Lightbulb className="size-4 text-[#6b4f00]" /> {x.name}</p>
                <p className="text-sm">{x.summary}, for {x.valid_days} days.</p>
                <ul className="space-y-1 text-sm text-muted">{x.facts.map((f: string) => <li key={f}>{f}.</li>)}</ul>
                <p className="text-sm">{x.why}</p>
                <Button size="sm" className="mt-auto self-start" disabled={busy} onClick={() => act("/api/schemes", { suggestion: x.name })}>Draft this scheme</Button>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section title="Schemes" aside={data ? `${data.schemes.length} in all` : ""}>
        {data?.schemes.length === 0 && <p className="text-sm text-muted">No scheme yet. Draft one from a suggestion or below.</p>}
        <ul className="space-y-3">
          {data?.schemes.map((s: any) => (
            <li key={s.scheme_id} className="rounded-xl border border-line p-4">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={TONE[s.status]}>{s.status}</Badge>
                <span className="font-semibold">{s.name}</span>
                <span className="font-mono text-xs text-muted">{s.scheme_id}</span>
                <span className="ml-auto flex gap-2">
                  {s.status === "draft" && (
                    <Button size="sm" disabled={busy || s.created_by === data.me} title={s.created_by === data.me ? "A colleague must approve what you drafted" : ""} onClick={() => act(`/api/schemes/${s.scheme_id}/approve`)}>Approve</Button>
                  )}
                  {s.status !== "retired" && <Button size="sm" variant="outline" disabled={busy} onClick={() => act(`/api/schemes/${s.scheme_id}/retire`)}>Retire</Button>}
                </span>
              </div>
              <p className="mt-2 text-sm">{s.summary}. Applies to {s.base_product}{s.targets.districts.length ? ` in ${s.targets.districts.join(", ")}` : " everywhere"}{s.targets.crops.length ? `, for ${s.targets.crops.join(", ")}` : ""}.</p>
              {s.why && <p className="mt-1 text-sm text-muted">{s.why}</p>}
              <p className="mt-2 text-xs text-muted">
                Drafted by {s.created_by} ({s.source}){s.approved_by && `, approved by ${s.approved_by}`}{s.valid_until && `, live until ${day(s.valid_until)}`}.
                {s.status === "draft" && s.created_by === data.me && " You drafted it, so a colleague must approve it."}
              </p>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Draft a scheme">
        <form onSubmit={create} className="grid gap-4 md:grid-cols-2">
          <label className="text-sm font-semibold">Name<Input className="mt-1" value={form.name} onChange={set("name")} placeholder="Kharif sowing support, Nashik" required /></label>
          <label className="text-sm font-semibold">Product it changes
            <select className="mt-1 h-11 w-full rounded-xl border border-line bg-paper px-3" value={form.base_product} onChange={set("base_product")}>
              {data?.products.map((p: any) => <option key={p.product} value={p.product}>{p.name}</option>)}
            </select>
          </label>
          <label className="text-sm font-semibold">Rate lower by (points, 0 to {data?.limits.max_rate_discount ?? 2})<Input className="mt-1" type="number" step="0.25" min="0" max={data?.limits.max_rate_discount ?? 2} value={form.rate_discount_pct} onChange={set("rate_discount_pct")} /></label>
          <label className="text-sm font-semibold">Processing fee % (empty keeps the product&rsquo;s)<Input className="mt-1" type="number" step="0.1" min="0" value={form.processing_fee_pct} onChange={set("processing_fee_pct")} /></label>
          <fieldset className="text-sm md:col-span-2">
            <legend className="font-semibold">Districts (none means everywhere)</legend>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2">
              {data?.districts.map((d: string) => (
                <label key={d} className="flex items-center gap-2"><input type="checkbox" checked={districts.includes(d)} onChange={(e) => setDistricts(e.target.checked ? [...districts, d] : districts.filter((x) => x !== d))} />{d}</label>
              ))}
            </div>
          </fieldset>
          <label className="text-sm font-semibold">Crops (comma separated, empty means all)<Input className="mt-1" value={form.crops} onChange={set("crops")} placeholder="wheat, gram" /></label>
          <label className="text-sm font-semibold">Runs for (days)<Input className="mt-1" type="number" min="7" max="365" value={form.valid_days} onChange={set("valid_days")} /></label>
          <label className="flex items-center gap-2 text-sm font-semibold md:col-span-2"><input type="checkbox" checked={insurance} onChange={(e) => setInsurance(e.target.checked)} /> Crop insurance is a condition</label>
          <label className="text-sm font-semibold md:col-span-2">Why<Textarea className="mt-1" rows={2} value={form.why} onChange={set("why")} /></label>
          <div className="md:col-span-2"><Button type="submit" disabled={busy}><Plus /> Save as a draft</Button></div>
        </form>
      </Section>
    </div>
  );
}
