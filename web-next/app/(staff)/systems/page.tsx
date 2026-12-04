"use client";
import useSWR from "swr";
import { useState } from "react";
import { CircleCheck, CircleX, Lock, Zap } from "lucide-react";
import { PageHead } from "@/components/page-head";
import { Section, Pairs } from "@/components/case/panels";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { fetcher, post } from "@/lib/api";

export default function Systems() {
  const { data, mutate } = useSWR<any>("/api/systems", fetcher, { refreshInterval: 10000 });
  const [form, setForm] = useState({ service: "*", latency_ms: "0", fail_next: "2", fail_pct: "0" });
  const [problem, setProblem] = useState<string | null>(null);
  const faults = Object.entries(data?.bus?.faults ?? {});

  async function apply(clear = false) {
    const res = await post("/api/systems/faults", clear ? { clear: "1" } : form);
    setProblem(res.problem ?? null);
    await mutate(res, { revalidate: false });
  }

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <PageHead title="Systems" lead="The service bus, the bank systems behind it, the MCP servers in front of it, and the stores." />
      {data && (
        <div className="grid gap-5 lg:grid-cols-3">
          <Section title="Service bus" aside={data.bus.up ? <Badge tone="green"><CircleCheck className="size-3.5" /> answering</Badge> : <Badge tone="red"><CircleX className="size-3.5" /> not answering</Badge>}>
            <Pairs rows={Object.entries(data.bus.summary ?? {}).map(([k, v]) => [k.replaceAll("_", " "), String(v)] as [string, string])} />
          </Section>
          <Section title="Stores" className="lg:col-span-2">
            <Pairs rows={[["Cases and audit log", data.database], ["Rules", data.rules_source], ["Files", `${data.files_dir}, ${data.documents} documents`]]} />
          </Section>
        </div>
      )}

      <Section title="Break something on purpose" aside="See how a case copes">
        <p className="mb-4 max-w-3xl text-sm text-muted">Slow a bus service down or make it fail, then send an application. A read that fails is tried three times, waiting longer each time; if it still fails, the file has a named gap and goes to a person.</p>
        <form className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5 lg:items-end" onSubmit={(e) => { e.preventDefault(); apply(); }}>
          <div className="space-y-1.5 lg:col-span-2">
            <Label htmlFor="service">Service</Label>
            <select id="service" value={form.service} onChange={(e) => setForm({ ...form, service: e.target.value })} className="h-11 w-full rounded-xl border border-line bg-paper px-3 text-[15px]">
              <option value="*">Every service</option>
              {(data?.bus?.catalogue ?? []).map((s: any) => <option key={s.id} value={s.id}>{s.id} ({s.system})</option>)}
            </select>
          </div>
          <div className="space-y-1.5"><Label htmlFor="lat">Delay, ms</Label><Input id="lat" value={form.latency_ms} onChange={(e) => setForm({ ...form, latency_ms: e.target.value })} inputMode="numeric" /></div>
          <div className="space-y-1.5"><Label htmlFor="next">Fail the next calls</Label><Input id="next" value={form.fail_next} onChange={(e) => setForm({ ...form, fail_next: e.target.value })} inputMode="numeric" /></div>
          <div className="space-y-1.5"><Label htmlFor="pct">Then fail, %</Label><Input id="pct" value={form.fail_pct} onChange={(e) => setForm({ ...form, fail_pct: e.target.value })} inputMode="numeric" /></div>
          <div className="flex gap-2 sm:col-span-2 lg:col-span-5">
            <Button type="submit"><Zap /> Apply</Button>
            {faults.length > 0 && <Button type="button" variant="outline" onClick={() => apply(true)}>Clear all faults</Button>}
          </div>
        </form>
        {problem && <p role="alert" className="mt-3 text-sm text-red">{problem}</p>}
        {faults.length > 0 && (
          <ul className="mt-4 space-y-1 text-sm">
            {faults.map(([svc, f]: [string, any]) => <li key={svc}><Badge tone="mustard">{svc === "*" ? "every service" : svc}</Badge> delay {f.latency_ms} ms, fail next {f.fail_next}, then {(f.fail_rate * 100).toFixed(0)}%</li>)}
          </ul>
        )}
      </Section>

      <Section title="Service catalogue" aside={`${data?.bus?.catalogue?.length ?? 0} services`}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="text-left text-xs text-muted"><tr><th className="pb-2">Service</th><th className="pb-2">System</th><th className="pb-2">Route</th><th className="pb-2">Kind</th><th className="pb-2">Consent</th></tr></thead>
            <tbody>
              {(data?.bus?.catalogue ?? []).map((s: any) => (
                <tr key={s.id} className="border-t border-line">
                  <td className="py-2 pr-3 font-mono text-xs">{s.id}</td>
                  <td className="py-2 pr-3">{s.system}</td>
                  <td className="py-2 pr-3 font-mono text-xs text-muted">{s.method} {s.path}</td>
                  <td className="py-2 pr-3">{s.writes ? <Badge tone="soil">writes</Badge> : "reads"}</td>
                  <td className="py-2">{s.consent && <Lock className="size-4 text-leaf" aria-label="Needs consent" />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title="MCP servers" aside="Each reaches only its own family of bus services">
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {Object.entries(data?.servers ?? {}).map(([name, tools]: [string, any]) => (
            <div key={name} className="rounded-xl border border-line p-4">
              <p className="font-mono text-sm font-bold">{name}</p>
              <ul className="mt-2 space-y-1.5 text-sm">
                {tools.map((t: any) => (
                  <li key={t.name} className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-xs">{t.name}</span>
                    {!t.read_only && <Badge tone="soil">writes</Badge>}
                    {t.consent && <Badge tone="green">{t.consent}</Badge>}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Section>
    </div>
  );
}
