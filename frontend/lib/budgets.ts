"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { Budget, BudgetInput } from "./types";

export function useBudgets() {
  return useQuery<Budget[]>({ queryKey: ["budgets"], queryFn: () => api.get<Budget[]>("/budgets") });
}

// Budget changes affect breach flags on the aggregates the dashboard renders.
function invalidateBudgetData(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["budgets"] });
  qc.invalidateQueries({ queryKey: ["aggregates"] });
  qc.invalidateQueries({ queryKey: ["forecast"] });
}

export function useCreateBudget() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: BudgetInput) => api.post<Budget>("/budgets", input),
    onSuccess: () => invalidateBudgetData(qc),
  });
}

export function useUpdateBudget() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: BudgetInput }) =>
      api.put<Budget>(`/budgets/${id}`, input),
    onSuccess: () => invalidateBudgetData(qc),
  });
}

export function useDeleteBudget() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del<void>(`/budgets/${id}`),
    onSuccess: () => invalidateBudgetData(qc),
  });
}
