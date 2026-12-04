import { StaffShell } from "@/components/shell/staff-shell";

export default function Layout({ children }: { children: React.ReactNode }) {
  return <StaffShell>{children}</StaffShell>;
}
