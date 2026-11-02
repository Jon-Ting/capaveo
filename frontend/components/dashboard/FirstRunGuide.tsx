"use client";

import Link from "next/link";

import { useOccurrences } from "../../lib/events";

// A wide window either side of now, so a brand-new account reads as empty however
// its (as-yet-nonexistent) events are dated. One year back, two years forward.
function firstRunWindow(): { start: string; end: string } {
  const now = new Date();
  const start = new Date(now.getFullYear() - 1, 0, 1);
  const end = new Date(now.getFullYear() + 2, 0, 1);
  return { start: start.toISOString(), end: end.toISOString() };
}

const { start, end } = firstRunWindow();

// A short onboarding checklist shown on the Calendar page while the account has no
// events yet: add events → set energy → set a budget (task 4.5). It disappears on
// its own once the first event exists, so there's nothing to dismiss.
export function FirstRunGuide() {
  const { data, isLoading, isError } = useOccurrences(start, end);

  // Don't flash the guide while the first fetch is in flight, or if it failed —
  // the calendar's own panel surfaces load errors.
  if (isLoading || isError || !data || data.length > 0) return null;

  return (
    <section className="first-run-guide" aria-label="Getting started">
      <h2>Welcome to Capaveo</h2>
      <p>Three steps to see your first forecast:</p>
      <ol>
        <li>
          <strong>Add some events</strong> — use <em>New event</em> in the top bar to put your
          upcoming commitments on the calendar.
        </li>
        <li>
          <strong>Set their energy</strong> — give each event an energy estimate (negative for
          restful ones) so the forecast knows what drains or restores you.
        </li>
        <li>
          <strong>Set a budget</strong> — add a weekly limit in{" "}
          <Link href="/dashboard/settings">Settings</Link> to get a heads-up before a stretch
          gets heavy.
        </li>
      </ol>
    </section>
  );
}
