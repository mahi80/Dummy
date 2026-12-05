"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import useSWR from "swr";
import { BadgeCheck, BookOpenText, CloudRain, PieChart, Scale, Sparkles, Gauge, Inbox, LayoutDashboard, LogOut, Menu, ScrollText, ServerCog, ShieldCheck, X } from "lucide-react";
import { useState } from "react";
import { Brand, SimulationNote } from "./brand";
import { signOut, useSession } from "./use-session";
import { fetcher } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Saathi } from "@/components/assistant/saathi";

const NAV = [
  { href: "/", label: "Desk", icon: LayoutDashboard },
  { href: "/queue", label: "Needs you", icon: Inbox, count: true },
  { href: "/portfolio", label: "Portfolio", icon: PieChart },
  { href: "/pre-approved", label: "Pre-approved offers", icon: BadgeCheck },
  { href: "/early-warning", label: "Early warning", icon: CloudRain },
  { href: "/schemes", label: "Schemes", icon: Sparkles },
  { href: "/model-risk", label: "Model risk", icon: Scale },
  { href: "/rules", label: "Products and rules", icon: ScrollText },
  { href: "/policy", label: "Policy", icon: BookOpenText },
  { href: "/systems", label: "Systems", icon: ServerCog },
  { href: "/controls", label: "Agent controls", icon: ShieldCheck },
];

export function StaffShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { session } = useSession();
  const [open, setOpen] = useState(false);
  // The waiting count travels with every page's JSON; the queue is the cheapest to ask.
  const { data } = useSWR<{ waiting_count: number }>("/api/queue", fetcher, { refreshInterval: 10000 });
  const nav = (
    <nav className="flex flex-col gap-1" aria-label="Sections">
      {NAV.map((item) => {
        const active = item.href === "/" ? path === "/" : path.startsWith(item.href) || (item.href === "/queue" && path.startsWith("/cases"));
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={() => setOpen(false)}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-xl px-3 py-2.5 text-[15px] font-semibold transition-colors",
              active ? "bg-white/12 text-white" : "text-white/75 hover:bg-white/8 hover:text-white",
            )}
          >
            <item.icon className="size-[18px]" />
            {item.label}
            {item.count && !!data?.waiting_count && (
              <span className="ml-auto rounded-full bg-mustard px-2 text-xs font-bold text-ink num">{data.waiting_count}</span>
            )}
          </Link>
        );
      })}
    </nav>
  );
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr]">
      <aside className={cn(
        "fixed inset-y-0 left-0 z-40 flex w-[248px] flex-col gap-8 bg-leaf-dark p-5 transition-transform lg:sticky lg:top-0 lg:h-dvh lg:translate-x-0",
        open ? "translate-x-0" : "-translate-x-full",
      )}>
        <div className="flex items-center justify-between">
          <Brand light />
          <button className="text-white lg:hidden" onClick={() => setOpen(false)} aria-label="Close menu"><X /></button>
        </div>
        {nav}
        <div className="mt-auto space-y-3 rounded-xl bg-white/8 p-3 text-white">
          <div className="flex items-center gap-2 text-sm">
            <Gauge className="size-4 text-mustard" />
            <span className="font-semibold">{session?.user?.name ?? "…"}</span>
          </div>
          <p className="text-xs text-white/70">
            {session?.is_underwriter ? "Underwriter" : "Viewer"}
            {session?.user?.provider === "demo" ? ", demo sign-in" : ""}
          </p>
          <button onClick={signOut} className="flex items-center gap-2 text-sm font-semibold text-white/85 hover:text-white">
            <LogOut className="size-4" /> Sign out
          </button>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-ink/40 lg:hidden" onClick={() => setOpen(false)} />}
      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-paper px-4 lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open menu"><Menu /></button>
          <Brand />
        </header>
        <main className="flex-1 px-4 py-6 sm:px-8 sm:py-8">{children}</main>
        <footer className="border-t border-line px-4 py-4 sm:px-8"><SimulationNote /></footer>
        <Saathi side="underwriter" />
      </div>
    </div>
  );
}
