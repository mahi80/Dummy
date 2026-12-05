"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Building2, ChevronRight, FileText, Factory, Landmark, Milk, Scissors, Store, Tractor, UserRound, Wheat } from "lucide-react";
import { Brand, SimulationNote } from "@/components/shell/brand";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { post, session, type Session } from "@/lib/api";
import { cn } from "@/lib/utils";

const SECTORS = [
  { icon: Wheat, label: "Crop loans" },
  { icon: Tractor, label: "Tractors" },
  { icon: Milk, label: "Dairy and poultry" },
  { icon: Store, label: "Kirana shops" },
  { icon: Factory, label: "Small firms" },
  { icon: Scissors, label: "Mudra" },
];

function SignIn() {
  const params = useSearchParams();
  const [info, setInfo] = useState<Session | null>(null);
  const [role, setRole] = useState<"applicant" | "underwriter">(params.get("role") === "underwriter" ? "underwriter" : "applicant");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  // A Google sign-in that was turned back (for example, not on the underwriter list).
  const [error, setError] = useState<string | null>(params.get("error"));

  // The free host puts the server to sleep when idle; the first call can fail or take up
  // to a minute. Keep asking until it answers, and never guess the sign-in method meanwhile.
  const [waking, setWaking] = useState(false);
  useEffect(() => {
    let stop = false;
    (async () => {
      for (let attempt = 0; !stop; attempt++) {
        try {
          const s = await session(true);
          if (s.user) window.location.href = s.role === "applicant" ? "/apply" : "/";
          setInfo(s);
          return;
        } catch {
          setWaking(true);
          await new Promise((r) => setTimeout(r, Math.min(2000 + attempt * 1000, 5000)));
        }
      }
    })();
    return () => {
      stop = true;
    };
  }, []);
  useEffect(() => setName(role === "applicant" ? "Lakshmi Patel" : "Asha Rao"), [role]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await post("/api/auth/demo", { name, role });
      if (res.error) throw new Error(res.error);
      const next = params.get("next");
      window.location.href = next && next.startsWith("/") && !next.startsWith("//") ? next : res.redirect ?? "/";
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in did not work. Try again.");
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-[1.1fr_1fr]">
      {/* The bank's side: who it lends to. */}
      <section className="relative flex flex-col justify-between gap-10 overflow-hidden bg-leaf-dark px-6 py-8 text-white sm:px-12 sm:py-12">
        <Brand light href="/login" />
        <div className="max-w-xl">
          <h1 className="font-display text-4xl font-bold leading-[1.05] sm:text-6xl">
            Credit for the farm, the dairy and the shop down the road.
          </h1>
          <p className="mt-6 max-w-lg text-lg text-white/80">
            Apply by chatting with the bank&apos;s assistant. It checks your KYC, your credit report and your documents, and
            shapes repayments around when your money comes in. Clean files get an offer in seconds; the rest go to a loan officer.
          </p>
        </div>
        <ul className="grid max-w-xl grid-cols-2 gap-2 sm:grid-cols-3">
          {SECTORS.map((s) => (
            <li key={s.label} className="flex items-center gap-2.5 rounded-xl bg-white/8 px-3 py-2.5 text-sm font-semibold">
              <s.icon className="size-5 text-mustard" /> {s.label}
            </li>
          ))}
        </ul>
        {/* Crop rows at the foot of the panel. */}
        <div aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-3 bg-[repeating-linear-gradient(100deg,#e9b308_0_14px,#1e6b3c_14px_18px)] opacity-90" />
      </section>

      {/* Signing in. */}
      <section className="flex flex-col justify-center bg-paper px-6 py-10 sm:px-12">
        <div className="mx-auto w-full max-w-md">
          <h2 className="font-display text-3xl font-bold">Sign in</h2>
          <p className="mt-2 text-muted">Choose your side of the counter.</p>

          <div role="radiogroup" aria-label="I am" className="mt-8 grid grid-cols-2 gap-3">
            {([
              { key: "applicant", title: "I want a loan", sub: "Apply and follow it", icon: UserRound },
              { key: "underwriter", title: "I work at the bank", sub: "Check and decide", icon: Landmark },
            ] as const).map((door) => (
              <button
                key={door.key}
                type="button"
                role="radio"
                aria-checked={role === door.key}
                onClick={() => setRole(door.key)}
                className={cn(
                  "flex flex-col items-start gap-2 rounded-2xl border-2 p-4 text-left transition-colors",
                  role === door.key ? "border-leaf bg-leaf-soft" : "border-line hover:border-leaf/50",
                )}
              >
                <door.icon className={cn("size-6", role === door.key ? "text-leaf" : "text-muted")} />
                <span className="font-display text-[17px] font-bold leading-tight">{door.title}</span>
                <span className="text-sm text-muted">{door.sub}</span>
              </button>
            ))}
          </div>

          {!info ? (
            <div role="status" className="mt-8 flex items-center gap-3 rounded-xl bg-surface p-4 text-sm">
              <span className="size-4 shrink-0 animate-spin rounded-full border-2 border-leaf border-t-transparent" />
              {waking
                ? "Waking the server up. It sleeps when nobody has used it for a while; this takes up to a minute."
                : "Loading…"}
            </div>
          ) : info.auth_mode === "google" ? (
            <div className="mt-8 space-y-3">
              {error && <p role="alert" className="rounded-xl bg-red-soft px-4 py-3 text-sm text-red">{error}</p>}
              {info.google_ready ? (
                <Button asChild size="lg" className="w-full">
                  <a href={`/auth/google?role=${role}`}>Continue with Google <ChevronRight /></a>
                </Button>
              ) : (
                <p className="rounded-xl bg-mustard-soft p-4 text-sm">Google sign-in is not set up on this server yet.</p>
              )}
              <p className="text-sm text-muted">
                {role === "underwriter" && info.staff_listed
                  ? "Only accounts on the bank's underwriter list can sign in here."
                  : "Any Google account with a verified email."}
              </p>
            </div>
          ) : (
            <form onSubmit={submit} className="mt-8 space-y-4">
              <div className="space-y-2">
                <Label htmlFor="name">Your name</Label>
                <Input id="name" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={60} autoComplete="name" />
              </div>
              {error && <p role="alert" className="rounded-xl bg-red-soft px-4 py-3 text-sm text-red">{error}</p>}
              <Button size="lg" className="w-full" disabled={busy}>
                {role === "applicant" ? "Start as an applicant" : "Open the desk"} <ChevronRight />
              </Button>
              <p className="flex items-start gap-2 text-xs text-muted">
                <Building2 className="mt-0.5 size-3.5 shrink-0" />
                Demo sign-in: no Google client is set up, so your name is taken on trust.
              </p>
            </form>
          )}
          <a href="/demo" className="mt-8 flex items-center gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm hover:border-leaf">
            <FileText className="size-5 shrink-0 text-leaf" />
            <span>
              <span className="block font-semibold text-ink">Demo kit</span>
              <span className="text-muted">Sample applicants and their documents to download.</span>
            </span>
            <ChevronRight className="ml-auto size-4 text-muted" />
          </a>
          <SimulationNote className="mt-12" />
        </div>
      </section>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <SignIn />
    </Suspense>
  );
}
