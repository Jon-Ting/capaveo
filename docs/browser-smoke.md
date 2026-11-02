# Browser smoke checklist

A short manual pass to run against a live instance (`docker compose up`) before shipping.
Most time-zone bugs only show up east of UTC, so **run the browser in Australia/Sydney**:
Chrome DevTools → ⋮ → More tools → Sensors → Location/Timezone → `Australia/Sydney`.

Expected: everything below works in one sitting without a reload.

1. **Register.** Sign up a fresh account. You land on the dashboard (not back on an empty
   login form), and the time zone is prefilled to `Australia/Sydney`.
2. **Create events in Sydney time.** Add a few timed events at Sydney local times, including
   a morning one (e.g. 09:00) and a late one (e.g. 23:30), with energy and money costs.
3. **Check calendar colours.** Each event colours its **own** local day — a Wednesday event
   colours Wednesday, not Thursday. Week starts on Monday. The intensity legend matches.
4. **Check the forecast.** The forecast includes **this week / today**, reads sensibly for a
   new account (a light week isn't "heavy"; a brand-new account shows "building your
   baseline", not "unavailable"), and tiles show friendly labels ("wk of 2 Nov"), not raw
   keys.
5. **Page forward 6 months.** Press › repeatedly. The calendar keeps its place (forward goes
   forward, no reset to the current month), stays mounted (no full-page spinner), and loads
   events for each visible range.
6. **Open the year view.** Switch to the year view. It loads the whole current year and shows
   that year's events (including Oct–Dec), not the wrong window.
7. **Log out and back in.** Log out, then log back in with the same account. The first login
   reaches the dashboard with your data (no empty-form bounce, no second attempt needed).

If any step fails, note the time zone and the exact event times — they are usually the clue.
