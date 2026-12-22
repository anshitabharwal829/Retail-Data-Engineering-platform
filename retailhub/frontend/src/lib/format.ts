const whole = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const paise = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });

/** "129900.00" -> "₹1,29,900" (Indian digit grouping); paise always show two digits: "₹1,199.20". */
export function formatINR(amount: string | number): string {
  const n = Number(amount);
  return Number.isInteger(n) ? whole.format(n) : paise.format(n);
}

const ist = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "Asia/Kolkata",
});

/** The API stores UTC; people in India read IST. */
export function formatIST(isoUtc: string): string {
  return ist.format(new Date(isoUtc));
}

const istDate = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "Asia/Kolkata" });

/** Date only, in IST: "22 Dec 2026". */
export function formatDateIST(isoUtc: string): string {
  return istDate.format(new Date(isoUtc));
}

const relative = new Intl.RelativeTimeFormat("en-IN", { numeric: "auto" });

/** "5 minutes ago", "yesterday"; falls back to the IST date after a week. */
export function timeAgo(isoUtc: string, now = Date.now()): string {
  const seconds = Math.round((new Date(isoUtc).getTime() - now) / 1000);
  const steps: [Intl.RelativeTimeFormatUnit, number][] = [["second", 60], ["minute", 60], ["hour", 24], ["day", 7]];
  let value = seconds;
  for (const [unit, size] of steps) {
    if (Math.abs(value) < size) return unit === "second" ? "just now" : relative.format(value, unit);
    value = Math.round(value / size);
  }
  return formatDateIST(isoUtc);
}
