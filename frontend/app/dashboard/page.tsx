"use client";

import dynamic from "next/dynamic";

import { AuthGuard } from "../../components/AuthGuard";
import { Loading } from "../../components/Loading";
import { NavBar } from "../../components/NavBar";
import { DateRangeProvider } from "../../lib/dateRange";

// FullCalendar is client-only; never render it on the server.
const CalendarView = dynamic(
  () => import("../../components/CalendarView").then((m) => m.CalendarView),
  { ssr: false, loading: () => <Loading /> }
);

// Recharts is also client-only; keep it out of the server bundle.
const LoadView = dynamic(
  () => import("../../components/LoadView").then((m) => m.LoadView),
  { ssr: false, loading: () => <Loading /> }
);

const ForecastSummaryPanel = dynamic(
  () => import("../../components/ForecastSummaryPanel").then((m) => m.ForecastSummaryPanel),
  { ssr: false, loading: () => <Loading /> }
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
      <DateRangeProvider>
        <main className="container">
          <h1 className="sr-only">Capaveo dashboard</h1>
          <CalendarView />
          <ForecastSummaryPanel />
          <LoadView />
          <TagBreakdown />
          <PeopleLoadPanel />
          <CalibrationPanel />
          <BudgetManager />
          <TagManager />
          <EventImport />
          <ConnectionsManager />
        </main>
      </DateRangeProvider>
    </AuthGuard>
  );
}
