import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap",
  {
    variants: {
      tone: {
        neutral: "bg-surface text-ink border border-line",
        green: "bg-leaf-soft text-leaf-dark",
        mustard: "bg-mustard-soft text-[#6b4f00]",
        red: "bg-red-soft text-red",
        sky: "bg-sky text-sky-dark",
        soil: "bg-soil-soft text-soil",
        solid: "bg-leaf text-white",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export function Badge({
  className,
  tone,
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
