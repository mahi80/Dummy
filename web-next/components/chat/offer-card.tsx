"use client";
import { useState } from "react";
import { CalendarDays, FileText, ThumbsDown, ThumbsUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { HarvestCalendar } from "@/components/harvest-calendar";
import { day, firstUpper, inr } from "@/lib/format";

export function OfferCard({
  id,
  offer,
  tailoring,
  answer,
  busy,
}: {
  id: string;
  offer: any;
  tailoring: any;
  answer?: (accept: boolean) => Promise<void>;
  busy?: boolean;
}) {
  const [showAll, setShowAll] = useState(false);
  const rows: [string, string][] = [
    ["Interest", `${offer.annual_rate_pct}% a year`],
    ["Processing fee", inr(offer.processing_fee)],
    ["Yearly cost, all in", `${offer.apr_pct}%`],
  ];
  if (offer.revolving) rows.push(["Repayment", firstUpper(offer.terms_text)]);
  else if (offer.installment) {
    rows.push(["Repayment", `${offer.installments} ${offer.repayment} of ${inr(offer.installment)}`]);
    rows.push(["First payment", day(offer.first_due)], ["Last payment", day(offer.due_date)], ["Total interest", inr(offer.total_interest)]);
  } else rows.push(["Repay by", `${day(offer.due_date)}, in one payment`]);
  const choice = tailoring?.choices?.[0];
  const schedule: any[] = offer.schedule ?? [];

  return (
    <section className="overflow-hidden rounded-3xl border border-line bg-paper" aria-labelledby="offer-h">
      <div className="bg-leaf-dark px-5 py-6 text-white sm:px-7">
        <p className="text-sm text-white/70">{offer.product_name ?? "Your offer"}</p>
        <h2 id="offer-h" className="mt-1 font-display text-4xl font-bold num sm:text-5xl">{inr(offer.amount)}</h2>
        <p className="mt-2 text-white/80">at {offer.annual_rate_pct}% a year. Nothing is booked until you accept.</p>
      </div>
      <div className="space-y-6 p-5 sm:p-7">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">
          {rows.map(([k, v]) => (
            <div key={k}>
              <dt className="text-xs font-semibold text-muted">{k}</dt>
              <dd className="mt-0.5 font-semibold num">{v}</dd>
            </div>
          ))}
        </dl>

        {tailoring?.cash_flow && (
          <div className="rounded-2xl bg-surface p-4 sm:p-5">
            <div className="mb-4 flex items-start gap-2.5">
              <CalendarDays className="mt-0.5 size-5 shrink-0 text-leaf" />
              <div>
                <h3 className="font-display font-bold">Fitted to when your money comes in</h3>
                {choice && <p className="mt-1 text-sm text-muted">{choice.why}</p>}
              </div>
            </div>
            <HarvestCalendar months={tailoring.cash_flow.months} schedule={schedule} revolving={offer.revolving} />
          </div>
        )}

        {schedule.length > 1 && (
          <div>
            <button className="text-sm font-semibold text-leaf underline-offset-2 hover:underline" onClick={() => setShowAll(!showAll)}>
              {showAll ? "Hide the schedule" : `See all ${schedule.length} payments`}
            </button>
            {showAll && (
              <div className="mt-3 max-h-72 overflow-auto rounded-xl border border-line">
                <table className="w-full text-sm num">
                  <thead className="sticky top-0 bg-surface text-left text-xs text-muted">
                    <tr><th className="px-3 py-2">Due</th><th className="px-3 py-2 text-right">Payment</th><th className="px-3 py-2 text-right">Interest</th><th className="px-3 py-2 text-right">Left</th></tr>
                  </thead>
                  <tbody>
                    {schedule.map((r) => (
                      <tr key={r.due} className="border-t border-line">
                        <td className="px-3 py-2">{day(r.due)}</td>
                        <td className="px-3 py-2 text-right font-semibold">{inr(r.payment)}</td>
                        <td className="px-3 py-2 text-right text-muted">{inr(r.interest)}</td>
                        <td className="px-3 py-2 text-right text-muted">{inr(r.balance)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        <a href={`/documents/${id}-kfs`} target="_blank" rel="noopener" className="flex items-center gap-2 text-sm font-semibold text-leaf underline-offset-2 hover:underline">
          <FileText className="size-4" /> Read the Key Fact Statement
        </a>

        {answer && (
          <div className="flex flex-col gap-3 border-t border-line pt-5 sm:flex-row sm:items-center">
            <Button size="lg" onClick={() => answer(true)} disabled={busy}><ThumbsUp /> Accept the offer</Button>
            <Button size="lg" variant="outline" onClick={() => answer(false)} disabled={busy}><ThumbsDown /> No, thank you</Button>
            <p className="text-xs text-muted sm:ml-auto sm:max-w-56">After you accept you have {offer.cooling_off_days} days to change your mind.</p>
          </div>
        )}
      </div>
    </section>
  );
}
