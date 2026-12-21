export function compact(n: number, digits = 2): string {
  const abs = Math.abs(n);
  if (abs >= 1_000_000) return `${trim(n / 1_000_000, digits)}M`;
  if (abs >= 1_000) return `${trim(n / 1_000, digits)}K`;
  return trim(n, digits);
}

function trim(n: number, digits: number): string {
  return Number(n.toFixed(digits)).toString();
}

/** Indian units for rupee amounts: K (thousand), L (lakh = 1,00,000), Cr (crore = 1,00,00,000). */
export function money(n: number, digits = 2): string {
  const abs = Math.abs(n);
  if (abs >= 1e7) return `₹${trim(n / 1e7, digits)}Cr`;
  if (abs >= 1e5) return `₹${trim(n / 1e5, digits)}L`;
  if (abs >= 1e3) return `₹${trim(n / 1e3, digits)}K`;
  return `₹${trim(n, digits)}`;
}
export const moneyFull = (n: number): string =>
  `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const pct = (n: number, digits = 2): string => `${n.toFixed(digits)}%`;
