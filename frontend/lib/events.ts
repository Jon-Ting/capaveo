"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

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

// Invalidate everything that depends on event data after a mutation.
function invalidateEventData(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["occurrences"] });
  qc.invalidateQueries({ queryKey: ["aggregates"] });
  qc.invalidateQueries({ queryKey: ["forecast"] });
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
    mutationFn: ({ id, input }: { id: string; input: EventInput }) =>
      api.put<EventModel>(`/events/${id}`, input),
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
    onSuccess: () => {
      invalidateEventData(qc);
      qc.invalidateQueries({ queryKey: ["occurrence-actuals"] });
      // Calibration is built from logged actuals.
      qc.invalidateQueries({ queryKey: ["calibration"] });
    },
  });
}

export function useImportEvents() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => uploadFile<ImportSummary>("/events/import.csv", file),
    onSuccess: () => {
      invalidateEventData(qc);
      // Import may create new tags.
      qc.invalidateQueries({ queryKey: ["tags"] });
    },
  });
}

export interface TagInput {
  name: string;
  color?: string;
  kind?: string;
}

function invalidateTagData(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["tags"] });
  // Tag edits/deletes change how events display and aggregate.
  qc.invalidateQueries({ queryKey: ["occurrences"] });
  qc.invalidateQueries({ queryKey: ["aggregates"] });
  qc.invalidateQueries({ queryKey: ["forecast"] });
}

export function useCreateTag() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: TagInput) => api.post<Tag>("/tags", input),
    onSuccess: () => invalidateTagData(qc),
  });
}

export function useUpdateTag() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: TagInput }) =>
      api.put<Tag>(`/tags/${id}`, input),
    onSuccess: () => invalidateTagData(qc),
  });
}

export function useDeleteTag() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del<void>(`/tags/${id}`),
    onSuccess: () => invalidateTagData(qc),
  });
}
