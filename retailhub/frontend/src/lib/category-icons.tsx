import {
  BookOpen, CookingPot, Dumbbell, HeartPulse, type LucideIcon, PenTool, Puzzle, Shirt, ShoppingBasket, Smartphone, Sparkles, Tag,
} from "lucide-react";

const ICONS: Record<string, LucideIcon> = {
  electronics: Smartphone, clothing: Shirt, books: BookOpen, "home-kitchen": CookingPot, beauty: Sparkles,
  sports: Dumbbell, toys: Puzzle, grocery: ShoppingBasket, health: HeartPulse, stationery: PenTool,
};

/** Soft background + icon colour per top-level category. */
const TINTS: Record<string, string> = {
  electronics: "bg-indigo-50 text-indigo-700", clothing: "bg-rose-50 text-rose-700", books: "bg-amber-50 text-amber-700",
  "home-kitchen": "bg-teal-50 text-teal-700", beauty: "bg-pink-50 text-pink-700", sports: "bg-green-50 text-green-700",
  toys: "bg-violet-50 text-violet-700", grocery: "bg-orange-50 text-orange-700", health: "bg-emerald-50 text-emerald-700",
  stationery: "bg-sky-50 text-sky-700",
};

const top = (slug: string) => Object.keys(ICONS).find((key) => slug === key || slug.startsWith(`${key}-`)) ?? "";

export const categoryIcon = (slug: string): LucideIcon => ICONS[top(slug)] ?? Tag;
export const categoryTint = (slug: string): string => TINTS[top(slug)] ?? "bg-muted text-slate-700";
