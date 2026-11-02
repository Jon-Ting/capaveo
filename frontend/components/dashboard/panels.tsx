"use client";

import dynamic from "next/dynamic";

import { Loading } from "../Loading";

// The dashboard panels, loaded client-side only: FullCalendar and Recharts are
// both client-only, and splitting them out of the server bundle keeps the static
// export small. Shared by the Calendar, Insights and Settings pages (task 4.5).

export const CalendarView = dynamic(
  () => import("../CalendarView").then((m) => m.CalendarView),
  { ssr: false, loading: () => <Loading /> }
);

export const LoadView = dynamic(
  () => import("../LoadView").then((m) => m.LoadView),
  { ssr: false, loading: () => <Loading /> }
);

export const ForecastSummaryPanel = dynamic(
  () => import("../ForecastSummaryPanel").then((m) => m.ForecastSummaryPanel),
  { ssr: false, loading: () => <Loading /> }
);

export const TagBreakdown = dynamic(
  () => import("../TagBreakdown").then((m) => m.TagBreakdown),
  { ssr: false }
);

export const TagManager = dynamic(
  () => import("../TagManager").then((m) => m.TagManager),
  { ssr: false }
);

export const BudgetManager = dynamic(
  () => import("../BudgetManager").then((m) => m.BudgetManager),
  { ssr: false }
);

export const EventImport = dynamic(
  () => import("../EventImport").then((m) => m.EventImport),
  { ssr: false }
);

export const ConnectionsManager = dynamic(
  () => import("../ConnectionsManager").then((m) => m.ConnectionsManager),
  { ssr: false }
);

export const CalibrationPanel = dynamic(
  () => import("../CalibrationPanel").then((m) => m.CalibrationPanel),
  { ssr: false }
);

export const SustainableEnergyControl = dynamic(
  () => import("../SustainableEnergyControl").then((m) => m.SustainableEnergyControl),
  { ssr: false }
);

export const CurrencyControl = dynamic(
  () => import("../CurrencyControl").then((m) => m.CurrencyControl),
  { ssr: false }
);

export const PeopleLoadPanel = dynamic(
  () => import("../PeopleLoadPanel").then((m) => m.PeopleLoadPanel),
  { ssr: false }
);

export const AccountPanel = dynamic(
  () => import("../AccountPanel").then((m) => m.AccountPanel),
  { ssr: false }
);
