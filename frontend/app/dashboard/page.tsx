"use client";

import dynamic from "next/dynamic";

import { AuthGuard } from "../../components/AuthGuard";
import { NavBar } from "../../components/NavBar";

// FullCalendar is client-only; never render it on the server.
const CalendarView = dynamic(
  () => import("../../components/CalendarView").then((m) => m.CalendarView),
  { ssr: false, loading: () => <p>Loading calendar…</p> }
);

// Recharts is also client-only; keep it out of the server bundle.
const LoadView = dynamic(
  () => import("../../components/LoadView").then((m) => m.LoadView),
  { ssr: false, loading: () => <p>Loading load…</p> }
);

const ForecastSummaryPanel = dynamic(
  () => import("../../components/ForecastSummaryPanel").then((m) => m.ForecastSummaryPanel),
  { ssr: false, loading: () => <p>Loading forecast…</p> }
);

const TagBreakdown = dynamic(
  () => import("../../components/TagBreakdown").then((m) => m.TagBreakdown),
  { ssr: false }
);

const TagManager = dynamic(
  () => import("../../components/TagManager").then((m) => m.TagManager),
  { ssr: false }
);

const BudgetManager = dynamic(
  () => import("../../components/BudgetManager").then((m) => m.BudgetManager),
  { ssr: false }
);

const EventImport = dynamic(
  () => import("../../components/EventImport").then((m) => m.EventImport),
  { ssr: false }
);

const ConnectionsManager = dynamic(
  () => import("../../components/ConnectionsManager").then((m) => m.ConnectionsManager),
  { ssr: false }
);

const CalibrationPanel = dynamic(
  () => import("../../components/CalibrationPanel").then((m) => m.CalibrationPanel),
  { ssr: false }
);

const PeopleLoadPanel = dynamic(
  () => import("../../components/PeopleLoadPanel").then((m) => m.PeopleLoadPanel),
  { ssr: false }
);

export default function DashboardPage() {
  return (
    <AuthGuard>
      <NavBar />
      <div className="container">
        <ForecastSummaryPanel />
        <LoadView />
        <TagBreakdown />
        <PeopleLoadPanel />
        <CalibrationPanel />
        <CalendarView />
        <BudgetManager />
        <TagManager />
        <EventImport />
        <ConnectionsManager />
      </div>
    </AuthGuard>
  );
}
