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
