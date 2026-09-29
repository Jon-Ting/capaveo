import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const importMock = vi.fn();

vi.mock("../lib/events", () => ({
  useImportEvents: () => ({ mutateAsync: importMock, isPending: false }),
}));

import { EventImport } from "../components/EventImport";

function csvFile() {
  return new File(["title,start_at\nx,2026-01-05"], "events.csv", { type: "text/csv" });
}

describe("EventImport", () => {
  it("uploads the chosen file and shows the summary", async () => {
    importMock.mockResolvedValueOnce({
      imported: 2,
      skipped: 1,
      errors: [{ row: 3, reason: "invalid start_at" }],
    });
    render(<EventImport />);
    const input = screen.getByLabelText("CSV file");
    fireEvent.change(input, { target: { files: [csvFile()] } });

    await waitFor(() => expect(importMock).toHaveBeenCalledOnce());
    expect(await screen.findByText(/imported 2, skipped 1/i)).toBeInTheDocument();
    expect(screen.getByText(/row 3: invalid start_at/i)).toBeInTheDocument();
  });

  it("shows an error message when the import fails", async () => {
    const { ApiError } = await import("../lib/api");
    importMock.mockRejectedValueOnce(new ApiError(400, "missing required columns"));
    render(<EventImport />);
    fireEvent.change(screen.getByLabelText("CSV file"), { target: { files: [csvFile()] } });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/missing required columns/i);
  });
});
