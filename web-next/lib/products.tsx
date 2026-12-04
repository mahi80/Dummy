import { Factory, Milk, Scissors, Sprout, Store, Tractor, Wheat, type LucideIcon } from "lucide-react";

const ICONS: Record<string, LucideIcon> = {
  crop_farming: Wheat,
  "crop-loan": Wheat,
  "tractor-loan": Tractor,
  dairy_poultry: Milk,
  "dairy-poultry": Milk,
  kirana: Store,
  "kirana-working-capital": Store,
  sme: Factory,
  "sme-working-capital": Factory,
  micro_enterprise: Scissors,
  mudra: Scissors,
};

export function iconFor(key?: string | null): LucideIcon {
  return (key && ICONS[key]) || Sprout;
}

/** Each product's tint: crops in leaf, machines in soil, animals in sky, business in mustard. */
export function toneFor(key?: string | null): "green" | "soil" | "sky" | "mustard" {
  if (!key) return "green";
  if (key.includes("tractor")) return "soil";
  if (key.includes("dairy")) return "sky";
  if (key.includes("crop")) return "green";
  return "mustard";
}

export function ProductIcon({ product, className }: { product?: string | null; className?: string }) {
  const Icon = iconFor(product);
  return <Icon className={className} aria-hidden="true" />;
}
