"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, uploadFile } from "./api";
import type { EventModel, Occurrence, OccurrenceActuals, Tag } from "./types";

export interface ImportSummary {
  imported: number;
  skipped: number;
  errors: { row: number; reason: string }[];
}

// An estimate; actuals are logged per occurrence (ActualInput).
export interface CostInput {
  resource_key: "energy" | "money";
  estimated_amount: string;
}

export interface ActualInput {
  resource_key: "energy" | "money";
  actual_amount: string;
}

export interface EventInput {
  title: string;
  description?: string | null;
  start_at: string;
  end_at: string;
  all_day?: boolean;
  tz?: string;
  rrule?: string | null;
  costs: CostInput[];
  tag_ids: string[];
}

export function useOccurrences(startISO: string, endISO: string) {
  return useQuery<Occurrence[]>({
    queryKey: ["occurrences", startISO, endISO],
    queryFn: () =>
      api.get<Occurrence[]>(
        `/events/occurrences?start=${encodeURIComponent(startISO)}&end=${encodeURIComponent(endISO)}`
      ),
    // Keep showing the previous window's events while the new one loads, so
    // paging the calendar never blanks it out (see CalendarView: it stays mounted).
    placeholderData: keepPreviousData,
  });
}

export function useEvent(id: string | null) {
  return useQuery<EventModel>({
    queryKey: ["event", id],
    queryFn: () => api.get<EventModel>(`/events/${id}`),
    enabled: !!id,
  });
}

export function useTags() {
  return useQuery<Tag[]>({ queryKey: ["tags"], queryFn: () => api.get<Tag[]>("/tags") });
}

// What one occurrence (identified by its start, as /events/occurrences returns it) cost.
export function useOccurrenceActuals(eventId: string | null, occurrenceStart?: string) {
  return useQuery<OccurrenceActuals>({
    queryKey: ["occurrence-actuals", eventId, occurrenceStart],
    queryFn: () =>
      api.get<OccurrenceActuals>(
        `/events/${eventId}/actuals?occurrence_start=${encodeURIComponent(occurrenceStart ?? "")}`
      ),
    enabled: !!eventId && !!occurrenceStart,
  });
}

// Every panel that reads from events and/or tags. One mutation to any of them can
// change the calendar, the aggregates and forecast, the people-load and calibration
// panels, and the actuals. Shared by event, tag, sync and import mutations so none of
// these panels go stale until a reload. Note: ["session"] is deliberately absent — a
// data mutation must never evict the current user.
const DEPENDENT_QUERY_KEYS = [
  "occurrences",
  "aggregates",
  "forecast",
  "tags",
  "people-load",
  "calibration",
  "occurrence-actuals",
] as const;

// Invalidate every panel that depends on event or tag data after a mutation.
export function invalidateEventData(qc: ReturnType<typeof useQueryClient>) {
  for (const key of DEPENDENT_QUERY_KEYS) {
    qc.invalidateQueries({ queryKey: [key] });
  }
}

export function useCreateEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: EventInput) => api.post<EventModel>("/events", input),
    onSuccess: () => invalidateEventData(qc),
  });
}

export function useUpdateEvent() {
  const qc = useQueryClient();
  return useMutation({
    // dropSeriesEdits confirms dropping a series' cancelled dates when a rule/start change
    // can't carry them (the backend returns 409 until it's set).
    mutationFn: ({
      id,
      input,
      dropSeriesEdits,
    }: {
      id: string;
      input: EventInput;
      dropSeriesEdits?: boolean;
    }) =>
      api.put<EventModel>(
        `/events/${id}${dropSeriesEdits ? "?drop_series_edits=true" : ""}`,
        input
      ),
    onSuccess: () => invalidateEventData(qc),
  });
}

export function useDeleteEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del<void>(`/events/${id}`),
    onSuccess: () => invalidateEventData(qc),
  });
}

export function useCancelOccurrence() {
  const qc = useQueryClient();
  return useMutation({
    // Adds an EXDATE so a single occurrence of a recurring event is skipped.
    mutationFn: ({ id, occurrenceStart }: { id: string; occurrenceStart: string }) =>
      api.post<EventModel>(`/events/${id}/cancel-occurrence`, {
        occurrence_start: occurrenceStart,
      }),
    onSuccess: () => invalidateEventData(qc),
  });
}

export function useSetOccurrenceActuals() {
  const qc = useQueryClient();
  return useMutation({
    // Replaces that occurrence's actuals: a resource left out is cleared.
    mutationFn: ({
      id,
      occurrenceStart,
      actuals,
    }: {
      id: string;
      occurrenceStart: string;
      actuals: ActualInput[];
    }) =>
      api.put<OccurrenceActuals>(`/events/${id}/actuals`, {
        occurrence_start: occurrenceStart,
        actuals,
      }),
    onSuccess: () => invalidateEventData(qc),
  });
}

export function useImportEvents() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => uploadFile<ImportSummary>("/events/import.csv", file),
    onSuccess: () => invalidateEventData(qc),
  });
}

export interface TagInput {
  name: string;
  color?: string;
  kind?: string;
  default_energy?: string | null;
  default_money?: string | null;
}

export function useCreateTag() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: TagInput) => api.post<Tag>("/tags", input),
    onSuccess: () => invalidateEventData(qc),
  });
}

export function useUpdateTag() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: TagInput }) =>
      api.put<Tag>(`/tags/${id}`, input),
    onSuccess: () => invalidateEventData(qc),
  });
}

export function useDeleteTag() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del<void>(`/tags/${id}`),
    onSuccess: () => invalidateEventData(qc),
  });
}
