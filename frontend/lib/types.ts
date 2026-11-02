// Shared API types mirroring the backend schemas.

export type ResourceKey = "time" | "energy" | "money";

export interface User {
  id: string;
  email: string;
  // IANA zone for the user's days, weeks, months, budgets and forecast.
  timezone: string;
  // ISO 4217 code money is displayed in (e.g. "USD", "AUD", "EUR").
  currency: string;
  // Optional sustainable weekly energy target; null means none (forecast uses the baseline).
  sustainable_weekly_energy: string | null;
}

export interface Tag {
  id: string;
  name: string;
  color: string;
  kind: string | null;
  // Optional per-tag default costs, seeded onto new events that tag it (null = none).
  default_energy: string | null;
  default_money: string | null;
}

// An event's estimate for one resource, shared by all its occurrences.
export interface Estimate {
  resource_key: ResourceKey;
  estimated_amount: string;
}

// One occurrence's estimate plus the actual logged for that occurrence (null if none).
export interface Cost extends Estimate {
  actual_amount: string | null;
}

export interface EventModel {
  id: string;
  title: string;
  description: string | null;
  start_at: string;
  end_at: string;
  all_day: boolean;
  tz: string;
  rrule: string | null;
  duration_hours: number;
  costs: Estimate[];
  tags: Tag[];
}

// What one occurrence of an event really cost (GET/PUT /events/{id}/actuals).
export interface OccurrenceActuals {
  event_id: string;
  occurrence_start: string;
  actuals: { resource_key: "energy" | "money"; actual_amount: string }[];
}

export interface Occurrence {
  event_id: string;
  title: string;
  start_at: string;
  end_at: string;
  all_day: boolean;
  duration_hours: number;
  is_recurring: boolean;
  costs: Cost[];
  tags: Tag[];
}

export interface ResourceTotals {
  time: string;
  energy: string;
  money: string;
  // Signed energy split into its two components: draining (sum of positive
  // occurrences) and restorative (sum of negative, kept negative). Together they
  // sum to the net `energy`. Optional only so older/partial fixtures stay valid;
  // the backend always sends both.
  energy_draining?: string;
  energy_restorative?: string;
}

// Logged-actual totals; a resource is null when no actual was logged (absent, not zero).
export interface ActualTotals {
  energy: string | null;
  money: string | null;
}

// Actual minus estimated per resource; null where no actual was logged.
export interface ResourceVariance {
  energy: string | null;
  money: string | null;
}

export interface TagBreakdown {
  tag: string;
  totals: ResourceTotals;
  actual?: ActualTotals | null;
  variance?: ResourceVariance | null;
}

export interface BreachMarker {
  period: string;
  resource_key: ResourceKey;
  tag: string | null;
  limit: string;
  actual: string;
  overage: string;
}

// One period of the requested window. Every period in the window is returned, in order;
// a period with no events has zero totals.
export interface AggregateBucket {
  period: string;
  totals: ResourceTotals;
  actual?: ActualTotals | null;
  variance?: ResourceVariance | null;
  // Occurrences starting in this period; 0 for a period with no events.
  occurrence_count?: number;
  // Trailing-window running totals; null unless a rolling window was requested.
  rolling?: ResourceTotals | null;
  by_tag: TagBreakdown[] | null;
  // Budget breaches for this period; null unless breach evaluation was requested.
  breaches?: BreachMarker[] | null;
}

export interface Budget {
  id: string;
  resource_key: ResourceKey;
  granularity: "day" | "week" | "month" | "year";
  limit_amount: string;
  tag_id: string | null;
}

export interface BudgetInput {
  resource_key: ResourceKey;
  granularity: "day" | "week" | "month" | "year";
  limit_amount: string;
  tag_id?: string | null;
}

// Forward capacity forecast. The backend defines the window from its own clock.
export type ForecastGranularity = "day" | "week" | "month";
export type ForecastStatus =
  | "within"
  | "near"
  | "over"
  | "manageable"
  | "heavy"
  | "restorative"
  | "building";
export type ForecastBasis = "budget" | "sustainable" | "baseline" | "building";

export interface ForecastAssessment {
  resource_key: ResourceKey;
  status: ForecastStatus;
  basis: ForecastBasis;
  tag: string | null;
  amount: string;
  anchor: string | null;
}

export interface ForecastPeriod {
  period: string;
  totals: ResourceTotals;
  assessments: ForecastAssessment[];
  breaches: BreachMarker[];
}

export interface ForecastSummary {
  granularity: ForecastGranularity;
  start: string;
  end: string;
  baseline: ResourceTotals | null;
  periods: ForecastPeriod[];
}

// Calendar sync (V2). Never carries token material.
export type SyncStatus = "ok" | "error" | "reconnect_required";

export interface CalendarConnection {
  id: string;
  provider: string;
  external_account: string;
  calendar_id: string;
  // Set when the user disconnected but kept their imported events; null means connected.
  disconnected_at: string | null;
  last_synced_at: string | null;
  last_sync_status: SyncStatus | null;
  last_sync_error: string | null;
  last_error_at: string | null;
}

export interface SyncErrorItem {
  ref: string;
  reason: string;
}

export interface DirectionSummary {
  created: number;
  updated: number;
  deleted: number;
  skipped: number;
  errors: SyncErrorItem[];
}

export interface SyncSummary {
  inbound: DirectionSummary;
  outbound: DirectionSummary;
}

// Non-secret sync capability flags. Only reports whether a provider is configured.
export interface SyncConfig {
  google_configured: boolean;
}
