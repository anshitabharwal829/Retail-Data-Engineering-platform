export function compact(n: number, digits = 2): string {
  const abs = Math.abs(n);
  if (abs >= 1_000_000) return `${trim(n / 1_000_000, digits)}M`;
  if (abs >= 1_000) return `${trim(n / 1_000, digits)}K`;
  return trim(n, digits);
}

function trim(n: number, digits: number): string {
  return Number(n.toFixed(digits)).toString();
}

export const money = (n: number, digits = 2): string => `$${compact(n, digits)}`;
export const moneyFull = (n: number): string =>
  `$${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const pct = (n: number, digits = 2): string => `${n.toFixed(digits)}%`;
