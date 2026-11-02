"use client";

import { DashboardShell } from "../../components/dashboard/DashboardShell";
import { FirstRunGuide } from "../../components/dashboard/FirstRunGuide";
import { CalendarView, ForecastSummaryPanel } from "../../components/dashboard/panels";
import { PanelBoundary } from "../../components/QueryState";

// The calendar-centric page: the calendar itself plus the forward forecast that
// reads from it (task 4.5). Analytics live under /dashboard/insights, management
// under /dashboard/settings.
export default function CalendarPage() {
  return (
    <DashboardShell title="Calendar">
      <FirstRunGuide />
      <PanelBoundary label="the calendar">
        <CalendarView />
      </PanelBoundary>
      <PanelBoundary label="the forecast">
        <ForecastSummaryPanel />
      </PanelBoundary>
    </DashboardShell>
  );
}
