"use client";
import { LogOut, FileText } from "lucide-react";
import { Brand, SimulationNote } from "./brand";
import { signOut, useSession } from "./use-session";
import { Button } from "@/components/ui/button";
import { Saathi } from "@/components/assistant/saathi";

export function ApplicantShell({ children }: { children: React.ReactNode }) {
  const { session } = useSession();
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-30 border-b border-line bg-paper/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-5xl items-center gap-3 px-4 sm:px-6">
          <Brand href="/apply" />
          <div className="ml-auto flex items-center gap-2">
            {session?.user && <span className="hidden text-sm text-muted sm:inline">{session.user.name}</span>}
            <Button asChild variant="ghost" size="sm">
              <a href="/demo" target="_blank" rel="noopener"><FileText /> <span className="hidden sm:inline">Demo kit</span></a>
            </Button>
            <Button variant="ghost" size="sm" onClick={signOut} aria-label="Sign out">
              <LogOut /> <span className="hidden sm:inline">Sign out</span>
            </Button>
          </div>
        </div>
      </header>
      <main className="flex-1">{children}</main>
      <Saathi side="applicant" />
      <footer className="border-t border-line bg-paper">
        <SimulationNote className="mx-auto max-w-5xl px-4 py-5 sm:px-6" />
      </footer>
    </div>
  );
}
