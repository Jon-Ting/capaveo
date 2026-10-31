"use client";

import { useMemo, useState } from "react";

import { ApiError } from "../lib/api";
import { useSession, useUpdateTimeZone } from "../lib/auth";
import { browserTimeZone, timeZoneOptions, zoneLabel } from "../lib/timezone";

// The zone Capaveo groups the user's days, weeks and months in. When it differs from the
// browser's zone (for example, an account created before zones were stored), offer that.
export function TimeZoneControl() {
  const { data: user } = useSession();
  const update = useUpdateTimeZone();
  const [error, setError] = useState<string | null>(null);
  const current = user?.timezone ?? "UTC";
  const browserZone = browserTimeZone();
  const options = useMemo(() => timeZoneOptions([current, browserZone]), [current, browserZone]);

  if (!user) return null;

  const save = async (zone: string) => {
    setError(null);
    try {
      await update.mutateAsync(zone);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not change the time zone");
    }
  };

  return (
    <div className="tz-control">
      <label className="inline-label">
        Time zone
        <select
          value={current}
          onChange={(e) => save(e.target.value)}
          disabled={update.isPending}
          aria-busy={update.isPending}
        >
          {options.map((zone) => (
            <option key={zone} value={zone}>
              {zoneLabel(zone)}
            </option>
          ))}
        </select>
      </label>
      {browserZone && browserZone !== current && (
        <button
          type="button"
          className="secondary"
          title={`Your browser is set to ${zoneLabel(browserZone)}`}
          onClick={() => save(browserZone)}
          disabled={update.isPending}
        >
          Use {zoneLabel(browserZone)}
        </button>
      )}
      {error && (
        <span role="alert" className="error">
          {error}
        </span>
      )}
    </div>
  );
}
