import { cn } from "@/lib/utils";
import { inrShort } from "@/lib/format";

type Month = { month: string; amount: number };
type Row = { due: string; payment: number };

const NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/**
 * The harvest calendar: twelve months of money coming into the account, with the
 * months the loan asks for money marked on top. It shows at a glance why the
 * instalments fall where they do.
 */
export function HarvestCalendar({
  months,
  schedule,
  revolving = false,
  className,
}: {
  months?: Month[] | null;
  schedule?: Row[] | null;
  revolving?: boolean;
  className?: string;
}) {
  const inflow = new Array(12).fill(0) as number[];
  for (const m of months ?? []) inflow[Number(m.month.slice(5, 7)) - 1] += m.amount;
  const top = Math.max(1, ...inflow);

  // The first year of payments, by calendar month.
  const pay = new Array(12).fill(0) as number[];
  if (schedule?.length) {
    const first = new Date(`${schedule[0].due}T00:00:00`);
    const horizon = new Date(first);
    horizon.setFullYear(first.getFullYear() + 1);
    for (const row of schedule) {
      const d = new Date(`${row.due}T00:00:00`);
      if (d < horizon) pay[d.getMonth()] += row.payment;
    }
  }
  const hasPay = pay.some(Boolean);
  const peak = inflow.indexOf(top);

  return (
    <figure className={cn("w-full", className)}>
      <div className="grid grid-cols-12 items-end gap-1.5 sm:gap-2" role="img"
        aria-label={`Money into the account by month, highest in ${NAMES[peak]}${hasPay ? "; months with a payment are marked" : ""}`}>
        {inflow.map((v, i) => (
          <div key={i} className="flex flex-col items-center gap-1">
            <div className="flex h-5 items-end">
              {pay[i] > 0 && (
                <span className="rounded-full bg-mustard px-1.5 py-px text-[10px] font-bold text-ink num" title={`Payment ${inrShort(pay[i])}`}>
                  {revolving ? "•" : inrShort(pay[i])}
                </span>
              )}
            </div>
            <div className="relative flex h-24 w-full items-end overflow-hidden rounded-md bg-surface">
              <div
                className={cn("w-full rounded-md", i === peak ? "bg-leaf" : "bg-leaf/55")}
                style={{ height: `${Math.max(4, (v / top) * 100)}%` }}
                title={`${NAMES[i]}: ${inrShort(v)} in`}
              />
            </div>
            <span className={cn("text-[11px] font-semibold", pay[i] > 0 ? "text-ink" : "text-muted")}>{NAMES[i]}</span>
          </div>
        ))}
      </div>
      <figcaption className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
        <span className="flex items-center gap-1.5"><span className="inline-block size-2.5 rounded-sm bg-leaf/55" /> Money into the account, last 12 months</span>
        {hasPay && (
          <span className="flex items-center gap-1.5"><span className="inline-block size-2.5 rounded-full bg-mustard" /> {revolving ? "Interest each month" : "Your payments, first year"}</span>
        )}
      </figcaption>
    </figure>
  );
}
