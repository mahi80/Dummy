import type { Metadata } from "next";
import Link from "next/link";
import { Brand, SimulationNote } from "@/components/shell/brand";

export const metadata: Metadata = { title: "Privacy · Agri & SME Lending" };

const KEPT: [string, string][] = [
  ["Signing in with Google", "Your name and email address. Nothing else: no contacts, files or calendar."],
  ["Your application", "Name, date of birth, gender, mobile, email, PAN, district and the answers you give in the chat. Use any 10-digit mobile number and a demo PAN."],
  ["Documents", "The PDFs you upload or the dummy copies you attach, stored as files with a checksum."],
  ["The Saathi assistant", "Each line you say or type to Saathi and each reply, so a person can check what it did. Your voice is turned into text by your own browser; no audio reaches the server."],
  ["Emails", "If you give an email address, the Key Fact Statement and sanction letter are sent there from the demo's Gmail account."],
  ["The audit trail", "Who did what and when, on each case. It cannot be edited, by design."],
];

const PROTECTED: [string, string][] = [
  ["Before a language model", "Names, address, date of birth, age, gender, PAN, Aadhaar, mobile, email and account numbers are replaced with placeholders such as ⟦NAME-A⟧. The model never sees them; its reply is filled back in on the server."],
  ["Guardrails", "Every message is checked first. Attempts to change the assistant's instructions, database commands, code, requests for other people's data and anything not about a loan are refused."],
  ["Nothing shared", "No advertising or analytics trackers, nothing loaded from other sites, and nothing sold or shared. Nothing here creates a real loan, a real credit enquiry or a real bank record."],
];

export default function Privacy() {
  return (
    <div className="min-h-dvh bg-surface">
      <header className="border-b border-line bg-paper">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-5 py-4">
          <Brand href="/login" />
          <Link href="/login" className="text-sm font-medium text-leaf underline-offset-4 hover:underline">
            Sign in
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-5 py-10 sm:py-14">
        <h1 className="font-display text-4xl font-bold tracking-tight text-ink sm:text-5xl">Privacy</h1>
        <p className="mt-4 max-w-2xl text-lg leading-relaxed text-muted">
          This is a simulation of a bank&rsquo;s lending desk. Every customer, loan, score and policy in it is synthetic.
          The only real personal data it handles is what you enter yourself.
        </p>

        <section className="mt-10">
          <h2 className="font-display text-2xl font-bold text-ink">What is kept</h2>
          <dl className="mt-4 divide-y divide-line rounded-xl border border-line bg-paper">
            {KEPT.map(([what, detail]) => (
              <div key={what} className="grid gap-1 px-5 py-4 sm:grid-cols-[13rem_1fr] sm:gap-6">
                <dt className="font-semibold text-ink">{what}</dt>
                <dd className="leading-relaxed text-muted">{detail}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="mt-10">
          <h2 className="font-display text-2xl font-bold text-ink">How it is protected</h2>
          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            {PROTECTED.map(([what, detail]) => (
              <div key={what} className="rounded-xl border border-line bg-paper p-5">
                <h3 className="font-semibold text-ink">{what}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-muted">{detail}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="mt-10 rounded-xl bg-leaf-soft p-6">
          <h2 className="font-display text-2xl font-bold text-ink">Removing your data</h2>
          <p className="mt-2 leading-relaxed text-ink/80">
            Signing out removes the sign-in cookie, which otherwise lasts eight hours. Audit records cannot be edited one by
            one; the operator of this server can clear the simulation&rsquo;s database, which removes them all. To ask for
            that, write to <a className="font-medium text-leaf underline underline-offset-2" href="mailto:kmsb80@gmail.com">kmsb80@gmail.com</a>.
          </p>
        </section>

        <SimulationNote className="mt-12" />
      </main>
    </div>
  );
}
