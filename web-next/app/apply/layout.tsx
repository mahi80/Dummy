import { ApplicantShell } from "@/components/shell/applicant-shell";

export default function Layout({ children }: { children: React.ReactNode }) {
  return <ApplicantShell>{children}</ApplicantShell>;
}
