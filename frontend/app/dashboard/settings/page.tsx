"use client";

import { DashboardShell } from "../../../components/dashboard/DashboardShell";
import {
  AccountPanel,
  BudgetManager,
  ConnectionsManager,
  CurrencyControl,
  EventImport,
  SustainableEnergyControl,
  TagManager,
} from "../../../components/dashboard/panels";
import { PanelBoundary } from "../../../components/QueryState";

// The management page: budgets, tags, CSV import and calendar connections
// (task 4.5). The time-zone control lives in the top nav, available everywhere.
export default function SettingsPage() {
  return (
    <DashboardShell title="Settings">
      <PanelBoundary label="currency">
        <CurrencyControl />
      </PanelBoundary>
      <PanelBoundary label="sustainable energy">
        <SustainableEnergyControl />
      </PanelBoundary>
      <PanelBoundary label="budgets">
        <BudgetManager />
      </PanelBoundary>
      <PanelBoundary label="tags">
        <TagManager />
      </PanelBoundary>
      <PanelBoundary label="event import">
        <EventImport />
      </PanelBoundary>
      <PanelBoundary label="connections">
        <ConnectionsManager />
      </PanelBoundary>
      <PanelBoundary label="account">
        <AccountPanel />
      </PanelBoundary>
    </DashboardShell>
  );
}
