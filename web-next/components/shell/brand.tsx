import Link from "next/link";
import { Sprout } from "lucide-react";
import { cn } from "@/lib/utils";

export function Brand({ href = "/", light = false, className }: { href?: string; light?: boolean; className?: string }) {
  return (
    <Link href={href} className={cn("flex items-center gap-2.5 font-display text-[17px] font-bold tracking-tight", light ? "text-white" : "text-ink", className)}>
      <span className={cn("grid size-8 place-items-center rounded-lg", light ? "bg-white/15" : "bg-leaf")}>
        <Sprout className="size-[18px] text-mustard" strokeWidth={2.4} />
      </span>
      <span>Agri &amp; SME Lending</span>
    </Link>
  );
}

export function SimulationNote({ className }: { className?: string }) {
  return (
    <p className={cn("text-xs text-muted", className)}>
      A simulation. Every customer, loan, score and policy here is synthetic; nothing is a real bank record or a real
      offer of credit. <a className="underline underline-offset-2" href="/privacy">Privacy</a>
    </p>
  );
}
