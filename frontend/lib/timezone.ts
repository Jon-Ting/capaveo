// The browser's IANA time zone, and the zone list offered when the user picks one.

/** The browser's IANA zone, e.g. "Australia/Sydney", or undefined if it can't be read. */
export function browserTimeZone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}

/** Sorted, de-duplicated zones for a picker; always includes UTC and the `extra` zones. */
export function timeZoneOptions(extra: (string | null | undefined)[] = []): string[] {
  let zones: string[] = [];
  try {
    zones = Intl.supportedValuesOf("timeZone");
  } catch {
    // Older browsers can't list zones; offer UTC and the extra zones only.
  }
  const picked = extra.filter((zone): zone is string => !!zone);
  return Array.from(new Set([...zones, "UTC", ...picked])).sort();
}

/** A zone name for display: "America/New_York" -> "America/New York". */
export function zoneLabel(zone: string): string {
  return zone.replace(/_/g, " ");
}
