# Calibration Analytics — Implementation Plan

Test-driven, each task a working increment. Backend `rtk uv run pytest`; frontend Vitest; ruff +
tsc at the end.

## 1. Backend calibration service + API

- [x] 1.1 `schemas/calibration.py`: `CalibrationStatOut`, `TagCalibrationOut`, `CalibrationReportOut`.
      _Req 1.1, 2.1, 3.1_
- [x] 1.2 `services/calibration.py`: `calibrate(events, key_map, start, end)` — event-level (one
      sample per event cost with a logged actual), per-resource + per-tag stats; signed & pct error;
      skip zero-estimate in pct; omit empty groups; exclude time.
      _Req 1.1–1.5, 2.1–2.3_
- [x] 1.3 `routers/calibration.py`: `GET /calibration?start=&end=`, user-scoped, 400 on end<start.
      Register in `main.py`.
      _Req 1.6, 1.7, 3.1–3.3_
- [x] 1.4 `tests/test_calibration.py`: math (signed/pct), absent-actual excluded, zero-estimate
      skipped, per-tag incl. multi-tag/untagged, date-range filter, user isolation, and the
      recurring-event-counted-once guarantee. (11 tests)
      _Req 1.1–1.7, 2.1–2.4, 3.2, 3.3_

## 2. Frontend calibration panel

- [x] 2.1 `lib/calibration.ts`: `useCalibration` hook + types mirroring the schema.
      _Req 4.4_
- [x] 2.2 `components/CalibrationPanel.tsx`: per-resource bias rows (over/under labels), per-tag
      diverging energy-bias bar chart sorted by magnitude, empty state.
      _Req 4.1–4.3_
- [x] 2.3 Wire into `dashboard/page.tsx` (dynamic, ssr:false).
      _Req 4.4_
- [x] 2.4 `__tests__/calibrationpanel.test.tsx`: per-resource bias with labels; empty state.
      _Req 4.1, 4.3_

## Definition of done
Backend + frontend tests pass; ruff format + check clean; tsc clean; panel wired into the dashboard;
every query user-scoped.
