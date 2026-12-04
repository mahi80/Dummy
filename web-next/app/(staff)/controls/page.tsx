"use client";
import useSWR from "swr";
import { Bot, Cog, FileLock2, Lock, Route, ShieldCheck, UserCheck } from "lucide-react";
import { PageHead } from "@/components/page-head";
import { Section } from "@/components/case/panels";
import { Badge } from "@/components/ui/badge";
import { fetcher } from "@/lib/api";

const ACTORS = [
  { icon: Route, who: "Fixed journey step", can: "Any tool, including the three that write", decides: "No: it runs the rule engine" },
  { icon: Bot, who: "Language-model agent", can: "Read-only tools only, with the case and consent fixed in code", decides: "No" },
  { icon: Cog, who: "Rule engine", can: "No tools", decides: "Yes: lane, limit, price, from the product's rule set" },
  { icon: UserCheck, who: "Underwriter", can: "No tools directly", decides: "Yes, for referred cases only; name on the record" },
];

const CHECKS = [
  ["Gateway", "Write tools only from fixed journey steps", "Refused and recorded as tool.refused"],
  ["Gateway", "Consent-bound tools need a valid consent for this case and data type", "Refused: no valid consent"],
  ["Gateway", "Time limit per attempt; reads retried with growing waits", "The source becomes a named data gap; a person decides"],
  ["Gateway", "Writes never re-sent; booking keyed by case, payout by loan", "Nothing is booked or paid twice"],
  ["Service bus", "Each MCP server may call only its own family of services", "403 from the bus"],
  ["Service bus", "Consent header on consent-bound services", "403 from the bus"],
  ["App", "Applicants see only their own cases; underwriters come from a named list", "403 or 404"],
];

const MODEL = [
  ["Reading uploaded documents", "Labels first; the model fills only missed fields, and only with values found in the document's text", "Labels alone; unreadable files go to a person"],
  ["Reading answers in the chat", "Each value passes the same validator as a typed answer", "Dropped; the question is asked again"],
  ["Wording the assistant's messages", "No number may appear that the scripted text lacks", "The scripted text is sent"],
  ["Answering policy questions", "Only this product's policy; similarity floor; no unsupported numbers", "The clause is quoted, or it declines to guess"],
  ["Credit memo narrative", "No number may appear that the case's facts lack", "The template memo, every figure with its source"],
  ["Model slow or failing", "20 s limit; paused 5 minutes after 3 failures", "Scripted chat carries on"],
];

const LANES = [
  { tone: "green" as const, lane: "Straight through", when: "No hard stop or referral, score at or above the green line, complete data", who: "Nobody: offer, acceptance, booking and payout run on their own" },
  { tone: "mustard" as const, lane: "Exception", when: "A referral rule fires, the score is in the review band, or a source did not answer", who: "The applicant may send a document first; then an underwriter" },
  { tone: "red" as const, lane: "Declined", when: "A hard stop fires: watchlist, write-off, NPA, KYC name mismatch, score below the cut-off", who: "Nobody approves it; reasons are given, review on request" },
];

export default function Controls() {
  const { data } = useSWR<any>("/api/systems", fetcher);
  const tools = Object.entries(data?.servers ?? {}).flatMap(([server, list]: [string, any]) => list.map((t: any) => ({ server, ...t })));
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHead
        title="Agent controls"
        lead="Who may call which tool, how model output is kept honest, what is recorded, and how only exceptions reach an underwriter. No language model approves, declines, prices or books a loan."
      />

      <Section title="Who may do what">
        <ul className="grid gap-3 md:grid-cols-2">
          {ACTORS.map((a) => (
            <li key={a.who} className="flex gap-3 rounded-xl bg-surface p-4">
              <a.icon className="mt-0.5 size-5 shrink-0 text-leaf" />
              <div className="text-sm">
                <p className="font-semibold">{a.who}</p>
                <p className="mt-1"><span className="text-muted">May call: </span>{a.can}</p>
                <p><span className="text-muted">May decide: </span>{a.decides}</p>
              </div>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Tool policy" aside={tools.length ? `${tools.length} tools, ${tools.filter((t) => t.read_only).length} open to agents, read live from the gateway` : undefined}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="text-left text-xs text-muted">
              <tr><th className="pb-2">MCP server</th><th className="pb-2">Tool</th><th className="pb-2">Kind</th><th className="pb-2">Consent</th><th className="pb-2">Agent may call</th></tr>
            </thead>
            <tbody>
              {tools.map((t) => (
                <tr key={t.name} className="border-t border-line">
                  <td className="py-2 pr-3 font-mono text-xs">{t.server}</td>
                  <td className="py-2 pr-3 font-mono text-xs" title={t.description}>{t.name}</td>
                  <td className="py-2 pr-3">{t.read_only ? "read" : <Badge tone="soil">write</Badge>}</td>
                  <td className="py-2 pr-3">{t.consent ? <span className="inline-flex items-center gap-1"><Lock className="size-3.5 text-leaf" />{t.consent}</span> : <span className="text-muted">none</span>}</td>
                  <td className="py-2">{t.read_only ? <Badge tone="green">yes</Badge> : <Badge tone="red">no</Badge>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title="Checks on every call">
        <Table head={["Layer", "Check", "When it fails"]} rows={CHECKS} />
      </Section>

      <Section title="Guarding against hallucination" aside="A model may add words, never facts">
        <Table head={["Where a model is used", "Check", "Fallback"]} rows={MODEL} />
        <p className="mt-4 text-sm text-muted">Never generated by a model: the decision, reasons, score, limit, price, schedule, document checks, Key Fact Statement, sanction letter and audit records.</p>
      </Section>

      <Section title="Audit and traceability">
        <ul className="grid gap-3 text-sm md:grid-cols-2">
          {[
            [FileLock2, "Hash-chained audit trail", "Every step, tool call, refusal, decision, message and payout; each record holds the hash of the one before; the database refuses edits and deletions."],
            [ShieldCheck, "Masked identifiers", "PAN and mobile are masked in tool-call records."],
            [Route, "Versioned rules and policy clauses", "Each decision names the rule set version; each reason names its policy clause."],
            [UserCheck, "People on the record", "Every underwriter decision carries their email, the amount and a note; a rejection must have one."],
          ].map(([Icon, t, d]: any) => (
            <li key={t} className="flex gap-3 rounded-xl bg-surface p-4">
              <Icon className="mt-0.5 size-5 shrink-0 text-leaf" />
              <div><p className="font-semibold">{t}</p><p className="mt-1 text-muted">{d}</p></div>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Exceptions only reach a person" aside="Sorted by the rule engine, from written rules">
        <ul className="grid gap-3 md:grid-cols-3">
          {LANES.map((l) => (
            <li key={l.lane} className="rounded-xl border border-line p-4 text-sm">
              <Badge tone={l.tone}>{l.lane}</Badge>
              <p className="mt-2"><span className="font-semibold">When: </span>{l.when}.</p>
              <p className="mt-1 text-muted">{l.who}.</p>
            </li>
          ))}
        </ul>
        <p className="mt-4 text-sm text-muted">
          A referral first asks the applicant for the document that would clear it. If the new document clears the only referral, the case returns to straight through with no person. What still needs judgement reaches the underwriter with a memo listing why, each reason with its clause, and every fact with its source.
        </p>
      </Section>
    </div>
  );
}

function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-sm">
        <thead className="text-left text-xs text-muted"><tr>{head.map((h) => <th key={h} className="pb-2 pr-3">{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-line align-top">{r.map((c, j) => <td key={j} className={j === 0 ? "py-2 pr-3 font-semibold" : "py-2 pr-3"}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
