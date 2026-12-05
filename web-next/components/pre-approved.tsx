"use client";
import { useState } from "react";
import { BadgeCheck, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { post } from "@/lib/api";
import { day, inr } from "@/lib/format";

/** An existing customer checks whether the bank has a loan offer waiting for them. */
export function PreApprovedCheck() {
  const [pan, setPan] = useState("");
  const [dob, setDob] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<any>(null);

  async function check(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      setResult(await post("/api/pre-approved/check", { pan, dob }));
    } catch (err) {
      setResult({ found: false, message: err instanceof Error ? err.message : "That did not go through. Try again." });
    } finally {
      setBusy(false);
    }
  }

  async function take() {
    setBusy(true);
    const res = await post("/api/apply/new", { offer_pan: pan, offer_dob: dob });
    window.location.href = res.redirect;
  }

  const offer = result?.offer;
  return (
    <section aria-labelledby="pre-h" className="rounded-2xl border border-line bg-paper p-5 sm:p-6">
      <div className="flex items-start gap-3">
        <BadgeCheck className="mt-0.5 size-6 shrink-0 text-leaf" />
        <div>
          <h2 id="pre-h" className="font-display text-xl font-bold">Already bank with us? You may have an offer waiting</h2>
          <p className="mt-1 text-sm text-muted">
            We look at your savings account and your loans with us, nothing else, and set an amount aside for you. Enter your PAN and date of birth to see it.
          </p>
        </div>
      </div>
      {!offer && (
        <form onSubmit={check} className="mt-4 grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <label className="text-sm font-semibold">
            PAN
            <Input className="mt-1 font-mono uppercase" value={pan} onChange={(e) => setPan(e.target.value)} placeholder="ABCPK1234D" required maxLength={10} autoComplete="off" />
          </label>
          <label className="text-sm font-semibold">
            Date of birth
            <Input className="mt-1" value={dob} onChange={(e) => setDob(e.target.value)} placeholder="14/06/1981" required inputMode="numeric" autoComplete="bday" />
          </label>
          <Button type="submit" disabled={busy || !pan || !dob}>
            <Search /> {busy ? "Checking…" : "Check my offer"}
          </Button>
        </form>
      )}
      {result && !result.found && <p role="status" className="mt-3 text-sm text-muted">{result.message}</p>}
      {offer && (
        <div className="mt-4 rounded-xl bg-leaf-soft/60 p-4 sm:p-5">
          <p className="text-sm text-muted">Pre-approved for {offer.name}, offer {offer.offer_id}</p>
          <p className="mt-1 font-display text-3xl font-bold num">Up to {inr(offer.amount)}</p>
          <p className="mt-1 font-semibold">{offer.product_name}</p>
          <ul className="mt-3 space-y-1 text-sm">
            {offer.reasons.map((r: string) => (
              <li key={r} className="flex gap-2"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-leaf" />{r}</li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-muted">
            Valid until {day(offer.valid_until)}. The amount is indicative: when you apply, and with your consent, the bank checks your credit bureau record and land records before it sanctions the loan.
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <Button onClick={take} disabled={busy}>{busy ? "Opening…" : "Apply with this offer"}</Button>
            <Button variant="outline" onClick={() => setResult(null)} disabled={busy}>Not now</Button>
          </div>
        </div>
      )}
    </section>
  );
}
