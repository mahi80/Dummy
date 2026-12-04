import { AlertTriangle, BadgeCheck, CircleHelp, CircleX, FileText, RotateCcw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { HarvestCalendar } from "@/components/harvest-calendar";
import { day, inr, pct } from "@/lib/format";
import { cn } from "@/lib/utils";

export function Section({ title, aside, children, className }: { title: string; aside?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-2xl border border-line bg-paper p-5 sm:p-6", className)}>
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-display text-lg font-bold">{title}</h2>
        {aside && <div className="text-sm text-muted">{aside}</div>}
      </div>
      {children}
    </section>
  );
}

export function Pairs({ rows, className }: { rows: [string, React.ReactNode][]; className?: string }) {
  return (
    <dl className={cn("grid gap-x-6 gap-y-3 sm:grid-cols-2", className)}>
      {rows.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs font-semibold text-muted">{k}</dt>
          <dd className="mt-0.5 break-words font-semibold num">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/* --- the applicant as typed, against the bank's record ------------------------------ */
export function ApplicantPanel({ applicant, caseId }: { applicant: any; caseId: string }) {
  if (!applicant) return null;
  return (
    <Section title="Applicant, as typed in the chat" aside={<a className="font-semibold text-leaf hover:underline" href={`/apply/${caseId}`}>Read the conversation</a>}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted"><tr><th className="pb-2"></th><th className="pb-2">Typed</th><th className="pb-2">Bank&apos;s record</th></tr></thead>
          <tbody>
            {applicant.rows.map(([label, typed, record]: string[]) => (
              <tr key={label} className="border-t border-line">
                <td className="py-2 pr-3 text-muted">{label}</td>
                <td className="py-2 pr-3 font-semibold">{typed}</td>
                <td className="py-2">
                  {record ?? <span className="text-muted">not read yet</span>}
                  {typed && record && typed !== record && <Badge tone="mustard" className="ml-2">differs</Badge>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pairs className="mt-4" rows={[...applicant.extra.map(([k, v]: string[]) => [k, v] as [string, string]), ["Customer", applicant.customer_id ? `${applicant.customer_id}${applicant.origin === "onboarded" ? ", opened by this application" : ""}` : null]]} />
    </Section>
  );
}

/* --- scorecard ------------------------------------------------------------------- */
export function Scorecard({ decision }: { decision: any }) {
  if (!decision?.scorecard) return null;
  return (
    <Section title="Scorecard" aside={<span className="num">{decision.score} of 100. Green from {decision.bands.green_from}, decline below {decision.bands.decline_below}</span>}>
      <ul className="space-y-3">
        {decision.scorecard.map((f: any) => (
          <li key={f.id} className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1">
            <span className="text-sm font-semibold">{f.label}</span>
            <span className="text-sm num text-muted">{f.points} / {f.max}</span>
            <div className="col-span-2 h-2 overflow-hidden rounded-full bg-surface">
              <div className={cn("h-full rounded-full", f.points / f.max >= 0.66 ? "bg-leaf" : f.points / f.max >= 0.34 ? "bg-mustard" : "bg-red")} style={{ width: `${(f.points / f.max) * 100}%` }} />
            </div>
            {f.text && <span className="col-span-2 text-xs text-muted">{f.text}</span>}
          </li>
        ))}
      </ul>
    </Section>
  );
}

/* --- limit, tailoring and the proposed terms ------------------------------------ */
export function LimitPanel({ lines, limit }: { lines: [string, string][]; limit: any }) {
  if (!lines?.length) return null;
  return (
    <Section title="Limit" aside={limit?.collateral_free_cap ? `Up to ${inr(limit.collateral_free_cap)} needs no security` : undefined}>
      <table className="w-full text-sm">
        <tbody>
          {lines.map(([label, amount], i) => (
            <tr key={i} className={cn("border-t border-line first:border-0", i === lines.length - 1 && "font-bold")}>
              <td className="py-2.5 pr-4">{label}</td>
              <td className="py-2.5 text-right num">{amount}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Section>
  );
}

export function TailoringPanel({ tailoring, offer }: { tailoring: any; offer: any }) {
  if (!tailoring) return null;
  return (
    <Section title="Tailored to this borrower" aside={tailoring.cash_flow ? `Income is ${tailoring.cash_flow.pattern}` : undefined}>
      {tailoring.cash_flow && <HarvestCalendar months={tailoring.cash_flow.months} schedule={offer?.schedule} revolving={offer?.revolving} className="mb-5" />}
      <ul className="space-y-3">
        {tailoring.choices.map((c: any) => (
          <li key={c.choice} className="rounded-xl bg-surface p-3.5">
            <p className="font-semibold">{c.choice} {c.policy_ref && <Badge className="ml-1">{c.policy_ref}</Badge>}</p>
            <p className="mt-1 text-sm text-muted">{c.why}</p>
          </li>
        ))}
      </ul>
      {tailoring.alternatives?.length > 0 && (
        <p className="mt-4 text-sm text-muted">Other products that fit: {tailoring.alternatives.map((a: any) => a.name).join(", ")}.</p>
      )}
    </Section>
  );
}

export function OfferTerms({ offer, title = "Proposed terms" }: { offer: any; title?: string }) {
  if (!offer) return null;
  return (
    <Section title={title}>
      <Pairs
        rows={[
          ["Amount", inr(offer.amount)],
          ["Interest", `${offer.annual_rate_pct}% a year`],
          ["Processing fee", inr(offer.processing_fee)],
          ["Yearly cost, all in", `${offer.apr_pct}%`],
          [offer.revolving ? "Servicing" : "Repayment", offer.revolving ? offer.terms_text : offer.installment ? `${offer.installments} ${offer.repayment} of ${inr(offer.installment)}` : `One payment by ${day(offer.due_date)}`],
          ["First payment", offer.first_due ? day(offer.first_due) : null],
          [offer.installment ? "Last payment" : "Repay by", day(offer.due_date)],
          ["Total interest", inr(offer.total_interest)],
        ]}
      />
    </Section>
  );
}

/* --- credit report --------------------------------------------------------------- */
const DPD: Record<string, string> = { mint: "bg-leaf", sun: "bg-mustard", rose: "bg-red", sky: "bg-sky-dark", "": "bg-line" };

export function CreditReport({ cibil }: { cibil: any }) {
  if (!cibil) return <Section title="Credit report"><p className="text-sm text-muted">Not read yet.</p></Section>;
  if (!cibil.found)
    return (
      <Section title="Credit report" aside={cibil.bureau}>
        <p className="flex items-center gap-2 text-sm"><CircleHelp className="size-4 text-mustard" /> No record at the bureau for this PAN: the applicant is new to credit.</p>
      </Section>
    );
  const pos = Math.min(100, Math.max(0, ((cibil.score - 300) / 600) * 100));
  return (
    <Section title="Credit report" aside={`${cibil.bureau}, report ${cibil.report_id}`}>
      <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
        <div>
          <p className="flex items-baseline gap-2">
            <span className="font-display text-5xl font-bold num">{cibil.score}</span>
            <span className="text-sm text-muted">of 900</span>
            <Badge tone={cibil.colour === "mint" ? "green" : cibil.colour === "sun" ? "mustard" : "red"} className="ml-1">{cibil.band}</Badge>
          </p>
          <div className="relative mt-3 h-2.5 rounded-full bg-[linear-gradient(90deg,var(--color-red)_0%,var(--color-red)_58%,var(--color-mustard)_58%,var(--color-mustard)_67%,var(--color-leaf)_67%)]">
            <span className="absolute -top-1 h-4.5 w-1.5 -translate-x-1/2 rounded-full border-2 border-paper bg-ink" style={{ left: `${pos}%` }} />
          </div>
          <p className="mt-2 flex justify-between text-[11px] text-muted num"><span>300</span><span>650</span><span>700</span><span>900</span></p>
        </div>
        <Pairs rows={[
          ["Active loans elsewhere", String(cibil.active_loans)],
          ["Outstanding", inr(cibil.outstanding)],
          ["Worst delay, 24 months", `${cibil.max_dpd_24m} days`],
          ["Written off, 24 months", cibil.written_off ? "Yes" : "No"],
          ["Enquiries, 6 months", String(cibil.enquiries_6m)],
        ]} />
      </div>
      {cibil.accounts?.length > 0 && (
        <div className="mt-6 overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="text-left text-xs text-muted">
              <tr><th className="pb-2">Account</th><th className="pb-2">Lender</th><th className="pb-2 text-right">Sanctioned</th><th className="pb-2 text-right">Outstanding</th><th className="pb-2 pl-4">Status</th><th className="pb-2">Last 24 months</th></tr>
            </thead>
            <tbody>
              {cibil.accounts.map((a: any, i: number) => (
                <tr key={i} className="border-t border-line align-top">
                  <td className="py-2.5 pr-3"><span className="font-semibold">{a.type}</span><br /><span className="text-xs text-muted">opened {day(a.opened)}</span></td>
                  <td className="py-2.5 pr-3">{a.lender}</td>
                  <td className="py-2.5 text-right num">{inr(a.sanctioned)}</td>
                  <td className="py-2.5 text-right num">{inr(a.outstanding)}</td>
                  <td className="py-2.5 pl-4">{a.status === "Written off" ? <Badge tone="red">{a.status}</Badge> : a.status}</td>
                  <td className="py-2.5">
                    <span className="flex gap-[3px]" title="Days past due each month, oldest on the left">
                      {a.cells.map((c: any, j: number) => <span key={j} title={`${c.dpd} days past due`} className={cn("h-4 w-[7px] rounded-[2px]", DPD[c.colour] ?? "bg-line")} />)}
                    </span>
                    {a.max_dpd > 0 && <span className="text-xs text-muted">worst {a.max_dpd} days</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}

/* --- GST and Udyam ---------------------------------------------------------------- */
export function BusinessPanel({ business }: { business: any }) {
  if (!business) return null;
  const { gst, udyam } = business;
  return (
    <Section title="Business records" aside="GST network and Udyam registry">
      {gst ? (
        <>
          <Pairs rows={[
            ["GSTIN", `${gst.gstin}, ${gst.status}`],
            ["Legal name", gst.trade_name && gst.trade_name !== gst.legal_name ? `${gst.legal_name}, trading as ${gst.trade_name}` : gst.legal_name],
            ["Turnover, 12 months", <span key="t">{inr(gst.turnover_12m)}{business.declared ? <span className="font-normal text-muted"> against {inr(business.declared)} declared</span> : null}{business.ratio !== null && business.ratio !== undefined && <Badge tone={business.ratio >= 0.75 ? "green" : "mustard"} className="ml-2">{pct(business.ratio)} of declared</Badge>}</span>],
            ["Returns filed on time", pct(gst.on_time_share)],
            ["Registered", day(gst.registered_on)],
          ]} />
          {business.filings?.length > 0 && (
            <figure className="mt-5">
              <div className="flex h-24 items-end gap-1.5">
                {business.filings.map((f: any) => (
                  <div key={f.period} className="flex flex-1 flex-col items-center gap-1" title={`${f.period}: ${inr(f.turnover)}${f.on_time ? "" : ", filed late"}`}>
                    <div className={cn("w-full rounded-t-md", f.on_time ? "bg-leaf/70" : "bg-mustard")} style={{ height: `${(f.height / 40) * 100}%` }} />
                  </div>
                ))}
              </div>
              <figcaption className="mt-2 flex gap-4 text-xs text-muted">
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-leaf/70" /> Monthly turnover, filed on time</span>
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-mustard" /> Filed late</span>
              </figcaption>
            </figure>
          )}
        </>
      ) : (
        <p className="flex items-center gap-2 text-sm"><AlertTriangle className="size-4 text-mustard" /> No GST registration on this PAN.</p>
      )}
      <div className="mt-5 border-t border-line pt-5">
        {udyam ? (
          <Pairs rows={[
            ["Udyam", `${udyam.udyam_no}, ${udyam.category} enterprise`],
            ["Enterprise", `${udyam.enterprise_name}, ${String(udyam.activity).toLowerCase()}`],
            ["Started", `${day(udyam.started_on)}${business.vintage !== null && business.vintage !== undefined ? `, ${Math.floor(business.vintage / 12)} years ${business.vintage % 12} months` : ""}`],
          ]} />
        ) : (
          <p className="flex items-center gap-2 text-sm"><AlertTriangle className="size-4 text-mustard" /> No Udyam registration on this PAN.</p>
        )}
      </div>
    </Section>
  );
}

/* --- documents ------------------------------------------------------------------ */
const RESULT = {
  passed: { tone: "green" as const, text: "Matches", icon: BadgeCheck },
  failed: { tone: "red" as const, text: "Does not match", icon: CircleX },
  unreadable: { tone: "mustard" as const, text: "Check by eye", icon: CircleHelp },
};

export function DocumentChecks({ checks, documents, onRestore }: { checks: any[]; documents: any[]; onRestore: (id: string) => void }) {
  return (
    <div className="space-y-5">
      <Section title="Documents the applicant uploaded" aside="Read from each file and compared with the application">
        {checks.length === 0 ? <p className="text-sm text-muted">No uploads were checked.</p> : (
          <ul className="space-y-4">
            {checks.map((d) => {
              const r = RESULT[d.result as keyof typeof RESULT] ?? RESULT.unreadable;
              return (
                <li key={d.kind} className="rounded-xl border border-line p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <r.icon className={cn("size-5", d.result === "passed" ? "text-leaf" : d.result === "failed" ? "text-red" : "text-mustard")} />
                    <a className="font-semibold hover:underline" href={`/documents/${d.doc_id}`} target="_blank" rel="noopener">{d.label}</a>
                    <Badge tone={r.tone}>{r.text}</Badge>
                  </div>
                  {d.note && <p className="mt-2 text-sm text-muted">{d.note}</p>}
                  {d.read_by && (
                    <p className="mt-2 text-xs text-muted">
                      Read by {d.read_by}{d.model_fields?.length ? `; the model found ${d.model_fields.join(", ")}` : ""}
                      {d.model_dropped?.length ? `; ignored ${d.model_dropped.join(", ")} (not in the document)` : ""}.
                    </p>
                  )}
                  {d.checks?.length > 0 && (
                    <table className="mt-3 w-full text-sm">
                      <thead className="text-left text-xs text-muted"><tr><th className="pb-1">Check</th><th className="pb-1">Application</th><th className="pb-1">Document</th><th className="pb-1">Result</th></tr></thead>
                      <tbody>
                        {d.checks.map((c: any) => (
                          <tr key={c.label} className="border-t border-line">
                            <td className="py-1.5 pr-3">{c.label}</td>
                            <td className="py-1.5 pr-3 text-muted">{c.expected ?? "—"}</td>
                            <td className="py-1.5 pr-3">{c.found ?? "—"}</td>
                            <td className={cn("py-1.5 font-semibold", c.result === "passed" ? "text-leaf" : c.result === "failed" ? "text-red" : "text-muted")}>{c.result === "passed" ? "Matches" : c.result === "failed" ? "Differs" : "Not found"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Section>
      <Section title="Files on record" aside="Flat files; the database keeps each one's path and checksum">
        <ul className="divide-y divide-line">
          {documents.map((d) => (
            <li key={d.doc_id} className="flex flex-wrap items-center gap-3 py-2.5 text-sm">
              <FileText className="size-4 text-muted" />
              <a href={`/documents/${d.doc_id}`} target="_blank" rel="noopener" className="font-semibold hover:underline">{d.title}</a>
              {d.from_applicant && <Badge tone="sky">not verified</Badge>}
              <span className="text-xs text-muted">{d.pages} page{d.pages === 1 ? "" : "s"}, {(d.bytes / 1024).toFixed(1)} KB</span>
              {d.missing && (
                <span className="ml-auto flex items-center gap-2">
                  <Badge tone="red">file missing</Badge>
                  {d.can_restore && <button onClick={() => onRestore(d.doc_id)} className="inline-flex items-center gap-1 text-xs font-semibold text-leaf"><RotateCcw className="size-3.5" /> Recreate</button>}
                </span>
              )}
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}

/* --- facts by source ------------------------------------------------------------ */
export function Facts({ groups }: { groups: any[] }) {
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      {groups.map((g) => (
        <Section key={g.source} title={g.source} aside={g.gap ? <Badge tone="mustard">did not answer</Badge> : undefined}>
          <dl className="space-y-2 text-sm">
            {g.rows.map(([k, v]: string[]) => (
              <div key={k} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] gap-3 border-t border-line pt-2 first:border-0 first:pt-0">
                <dt className="text-muted">{k}</dt>
                <dd className="break-words font-semibold">{v}</dd>
              </div>
            ))}
          </dl>
        </Section>
      ))}
    </div>
  );
}


/* --- why the rules did not decide alone ---------------------------------------- */
export function WhyHere({ decision, docChecks, requests, supplied }: { decision: any; docChecks: any[]; requests: any[]; supplied: Record<string, string | null> }) {
  if (!decision || decision.lane === "green") return null;
  const reasons = (decision.reasons ?? []).filter((r: any) => r.kind !== "info");
  const failed = (docChecks ?? []).filter((d) => d.result !== "passed");
  const gaps: string[] = decision.features?.data_gaps ?? [];
  const decline = decision.lane === "decline";
  return (
    <section className={cn("rounded-2xl border-2 p-5 sm:p-6", decline ? "border-red/40 bg-red-soft/40" : "border-mustard bg-mustard-soft/40")}>
      <h2 className="font-display text-lg font-bold">{decline ? "Why the rules declined this" : "Why this did not go straight through"}</h2>
      <p className="mt-1 text-sm text-muted">
        {decline
          ? "A hard stop fired. No one may approve it; the reasons below go to the applicant where policy allows."
          : `The rule engine scored it ${decision.score} (straight through from ${decision.bands.green_from}) and these rules asked for a person.`}
      </p>
      <ol className="mt-4 space-y-2.5">
        {reasons.map((r: any, i: number) => (
          <li key={r.code} className="flex gap-3 text-sm">
            <span className={cn("grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold text-white", r.kind === "hard_stop" ? "bg-red" : "bg-[#8a6500]")}>{i + 1}</span>
            <span><span className="font-semibold">{r.text}.</span> <span className="text-muted">{r.code}, policy {r.policy_ref}</span></span>
          </li>
        ))}
      </ol>
      {(failed.length > 0 || gaps.length > 0 || requests?.length > 0) && (
        <dl className="mt-4 grid gap-3 border-t border-line pt-4 text-sm sm:grid-cols-3">
          <div><dt className="text-xs font-semibold text-muted">Documents not matching</dt><dd className="mt-0.5">{failed.length ? failed.map((d) => d.label).join(", ") : "none"}</dd></div>
          <div><dt className="text-xs font-semibold text-muted">Sources that did not answer</dt><dd className="mt-0.5">{gaps.length ? gaps.join(", ") : "none"}</dd></div>
          <div><dt className="text-xs font-semibold text-muted">Asked of the applicant</dt><dd className="mt-0.5">{requests?.length ? requests.map((r: any) => `${r.label}${supplied?.[r.key] ? " (sent)" : supplied && r.key in supplied ? " (not sent)" : ""}`).join(", ") : "nothing"}</dd></div>
        </dl>
      )}
    </section>
  );
}
