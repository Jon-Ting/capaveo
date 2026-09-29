// Shared resource-value formatters. One place so money/energy/hours render
// consistently across every panel (task V1). Built on Intl.NumberFormat.

// Single-currency for now (product is USD-only). Currency style gives the
// symbol + thousands separator + 2 decimals for free.
const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

// Energy is a unitless signed score, one decimal, with thousands separators.
const energy = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

// Hours: one decimal, thousands separators.
const hours = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

/** Money as USD currency: e.g. 1234.5 -> "$1,234.50". */
export function formatMoney(value: number): string {
  // Guard -0 so we never render "-$0.00".
  return money.format(value === 0 ? 0 : value);
}

/**
 * Energy score, one decimal. With `signed`, positive values get a leading "+"
 * (draining) and negatives keep their "−"; matches the existing panel UI where
 * a signed value distinguishes draining from restorative without color alone.
 */
export function formatEnergy(value: number, opts?: { signed?: boolean }): string {
  const safe = value === 0 ? 0 : value;
  const text = energy.format(safe);
  if (opts?.signed && safe > 0) return `+${text}`;
  return text;
}

/** Hours, one decimal. With `unit`, appends " h" (e.g. "3.5 h"). */
export function formatHours(value: number, opts?: { unit?: boolean }): string {
  const text = hours.format(value === 0 ? 0 : value);
  return opts?.unit ? `${text} h` : text;
}
