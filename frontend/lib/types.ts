// Shared API types mirroring the backend schemas.

export type ResourceKey = "time" | "energy" | "money";

export interface User {
  id: string;
  email: string;
}

export interface Tag {
  id: string;
  name: string;
  color: string;
  kind: string | null;
}

export interface Cost {
  resource_key: ResourceKey;
  estimated_amount: string;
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
  costs: Cost[];
  tags: Tag[];
}

export interface Occurrence {
  event_id: string;
  title: string;
  start_at: string;
  end_at: string;
  duration_hours: number;
  is_recurring: boolean;
  costs: Cost[];
  tags: Tag[];
}

export interface ResourceTotals {
  time: string;
  energy: string;
  money: string;
}

export interface TagBreakdown {
  tag: string;
  totals: ResourceTotals;
}

export interface AggregateBucket {
  period: string;
  totals: ResourceTotals;
  by_tag: TagBreakdown[] | null;
}
