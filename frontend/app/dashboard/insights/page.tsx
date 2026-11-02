"use client";

import { DashboardShell } from "../../../components/dashboard/DashboardShell";
import {
  CalibrationPanel,
  LoadView,
  PeopleLoadPanel,
  TagBreakdown,
} from "../../../components/dashboard/panels";
import { PanelBoundary } from "../../../components/QueryState";

// The analytics page: load over time, tag and people breakdowns, and estimate
// calibration (task 4.5). All read the shared date-range window.
export default function InsightsPage() {
  return (
    <DashboardShell title="Insights">
      <PanelBoundary label="the load view">
        <LoadView />
      </PanelBoundary>
      <PanelBoundary label="the tag breakdown">
        <TagBreakdown />
      </PanelBoundary>
      <PanelBoundary label="the people load panel">
        <PeopleLoadPanel />
      </PanelBoundary>
      <PanelBoundary label="the calibration panel">
        <CalibrationPanel />
      </PanelBoundary>
    </DashboardShell>
  );
}
