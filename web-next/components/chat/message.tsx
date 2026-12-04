import { FileText, Sprout } from "lucide-react";
import { cn } from "@/lib/utils";

export type Msg = { who: "bot" | "you"; text: string; time: string; doc?: { doc_id: string; title: string } | null };

export function Message({ m }: { m: Msg }) {
  const mine = m.who === "you";
  return (
    <li className={cn("flex items-end gap-2.5", mine && "flex-row-reverse")}>
      {!mine && (
        <span className="grid size-8 shrink-0 place-items-center rounded-full bg-leaf" aria-hidden>
          <Sprout className="size-4 text-mustard" strokeWidth={2.4} />
        </span>
      )}
      <div
        className={cn(
          "max-w-[85%] rounded-2xl px-4 py-3 text-[15px] leading-relaxed sm:max-w-[75%]",
          mine ? "rounded-br-md bg-leaf text-white" : "rounded-bl-md border border-line bg-paper",
        )}
      >
        {m.text.split("\n").map((line, i) => (
          <p key={i} className={cn(i > 0 && "mt-2")}>{line}</p>
        ))}
        {m.doc && (
          <a
            href={`/documents/${m.doc.doc_id}`}
            target="_blank"
            rel="noopener"
            className={cn("mt-2 flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm font-semibold", mine ? "bg-white/15" : "bg-surface")}
          >
            <FileText className="size-4" /> {m.doc.title}
          </a>
        )}
        <p className={cn("mt-1 text-[11px]", mine ? "text-white/60" : "text-muted")}>{m.time}</p>
      </div>
    </li>
  );
}

export function Working() {
  return (
    <li className="flex items-end gap-2.5" aria-live="polite">
      <span className="grid size-8 shrink-0 place-items-center rounded-full bg-leaf" aria-hidden>
        <Sprout className="size-4 text-mustard" strokeWidth={2.4} />
      </span>
      <div className="flex items-center gap-1 rounded-2xl rounded-bl-md border border-line bg-paper px-4 py-4">
        <span className="sr-only">Working on it</span>
        <span className="working-dot size-2 rounded-full bg-leaf" />
        <span className="working-dot size-2 rounded-full bg-leaf" />
        <span className="working-dot size-2 rounded-full bg-leaf" />
      </div>
    </li>
  );
}
