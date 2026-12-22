const inr = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 2,
  minimumFractionDigits: 0,
});

/** "129900.00" -> "₹1,29,900" (Indian digit grouping). */
export function formatINR(amount: string | number): string {
  return inr.format(Number(amount));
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
