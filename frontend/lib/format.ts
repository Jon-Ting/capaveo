// Shared resource-value formatters. One place so money/energy/hours render
// consistently across every panel (task V1). Built on Intl.NumberFormat.

// Money renders in the user's chosen ISO 4217 currency. The formatter is held at
// module level and swapped by setMoneyCurrency() when the session loads or the
// setting changes, so every formatMoney() call site stays unchanged (threading a
// currency through all of them would be invasive). Currency style gives the
// symbol + thousands separator + 2 decimals for free; Intl tolerates unknown codes
// by showing the code itself.
// ponytail: module-level formatter, not a context. Call sites read it directly;
// setMoneyCurrency is driven from the single session chokepoint in lib/auth.
let money = makeMoneyFormat("USD");

function makeMoneyFormat(currency: string): Intl.NumberFormat {
  try {
    return new Intl.NumberFormat("en-US", { style: "currency", currency });
  } catch {
    // An invalid code (shouldn't reach here; backend validates ^[A-Z]{3}$) falls back to USD.
    return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  }
}

/** Set the currency money is formatted in (ISO 4217 code). Called from the session. */
export function setMoneyCurrency(currency: string): void {
  money = makeMoneyFormat(currency);
}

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

/** Money in the user's currency: e.g. 1234.5 -> "$1,234.50" (USD default). */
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

/**
 * Trim trailing zeros from a backend decimal string for a number input's value,
 * so an integer estimate like "2.00" shows as "2" (and "5.50" as "5.5"). Keeps
 * non-numeric strings untouched; the value stays numerically equal.
 */
export function trimDecimal(value: string): string {
  if (value.trim() === "" || Number.isNaN(Number(value))) return value;
  return String(Number(value));
}
