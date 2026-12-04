import { Badge } from "@/components/ui/badge";

const TONE: Record<string, "green" | "mustard" | "red" | "sky" | "neutral"> = {
  mint: "green",
  sun: "mustard",
  rose: "red",
  sky: "sky",
};

export function StatusBadge({ text, colour }: { text: string; colour?: string }) {
  return <Badge tone={TONE[colour ?? ""] ?? "neutral"}>{text}</Badge>;
}
