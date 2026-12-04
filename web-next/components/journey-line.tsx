import { Check, CircleDot, Hourglass, X } from "lucide-react";
import { cn } from "@/lib/utils";

export type Station = { key: string; name: string; state: string; note: string; siding: boolean };

const DOT: Record<string, string> = {
  done: "bg-leaf text-white border-leaf",
  current: "bg-paper text-leaf border-leaf",
  waiting: "bg-mustard text-ink border-mustard",
  stopped: "bg-red text-white border-red",
  ahead: "bg-paper text-muted border-line",
  unused: "bg-paper text-muted border-line border-dashed",
};

function Glyph({ state }: { state: string }) {
  if (state === "done") return <Check className="size-3.5" strokeWidth={3} />;
  if (state === "current") return <CircleDot className="size-3.5" />;
  if (state === "waiting") return <Hourglass className="size-3.5" />;
  if (state === "stopped") return <X className="size-3.5" strokeWidth={3} />;
  return null;
}

/** Where a case is: consent → KYC → data → decision → (underwriter) → offer → paid. */
export function JourneyLine({ stations, compact = false }: { stations: Station[]; compact?: boolean }) {
  const shown = stations.filter((s) => !(s.siding && s.state === "unused" && compact));
  if (compact) {
    return (
      <div className="flex items-center gap-1" aria-label="Journey">
        {shown.map((s, i) => (
          <span key={s.key} className="flex items-center gap-1">
            <span
              title={`${s.name}: ${s.state}`}
              className={cn("inline-block size-2.5 rounded-full border-2", DOT[s.state] ?? DOT.ahead)}
            />
            {i < shown.length - 1 && <span className="h-px w-2.5 bg-line" />}
          </span>
        ))}
      </div>
    );
  }
  return (
    <ol className="flex w-full items-start overflow-x-auto pb-1" aria-label="Journey">
      {shown.map((s, i) => (
        <li key={s.key} className={cn("flex min-w-[84px] flex-1 flex-col items-center text-center", s.siding && "opacity-90")}>
          <div className="flex w-full items-center">
            <span className={cn("h-0.5 flex-1", i === 0 ? "bg-transparent" : s.state === "ahead" || s.state === "unused" ? "bg-line" : "bg-leaf")} />
            <span
              className={cn(
                "grid size-7 place-items-center rounded-full border-2",
                DOT[s.state] ?? DOT.ahead,
                s.state === "current" && "ring-4 ring-leaf/15",
              )}
            >
              <Glyph state={s.state} />
            </span>
            <span
              className={cn(
                "h-0.5 flex-1",
                i === shown.length - 1 ? "bg-transparent" : shown[i + 1].state === "ahead" || shown[i + 1].state === "unused" ? "bg-line" : "bg-leaf",
              )}
            />
          </div>
          <span className={cn("mt-1.5 text-xs font-semibold", s.state === "ahead" || s.state === "unused" ? "text-muted" : "text-ink")}>
            {s.name}
          </span>
          {s.note && <span className="mt-0.5 max-w-[110px] text-[11px] leading-tight text-muted">{s.note}</span>}
        </li>
      ))}
    </ol>
  );
}
