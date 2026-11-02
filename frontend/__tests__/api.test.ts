import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, setUnauthorizedHandler, uploadFile } from "../lib/api";

// Stub fetch at the network boundary with a real Response, built fresh per call.
function respond(body: string, status: number, statusText = "") {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status, statusText })));
}

// The rejection value of a request (or its result, if it unexpectedly succeeds).
const errorOf = (p: Promise<unknown>) => p.catch((e: unknown) => e);

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("api error messages", () => {
  it("joins the msg of each 422 detail item and drops pydantic's 'Value error, ' prefix", async () => {
    const detail = [
      { type: "value_error", loc: ["body"], msg: "Value error, end_at must be on or after start_at" },
      { type: "missing", loc: ["body", "title"], msg: "Field required" },
    ];
    respond(JSON.stringify({ detail }), 422, "Unprocessable Entity");
    const err = await errorOf(api.post("/events", {}));
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({
      status: 422,
      message: "end_at must be on or after start_at; Field required",
    });
  });

  it("shows the backend's message for an invalid email", async () => {
    // FastAPI's 422 body for registering with review@localhost.
    const msg =
      "value is not a valid email address: The part after the @-sign is not valid. It should have a period.";
    const detail = [{ type: "value_error", loc: ["body", "email"], msg, input: "review@localhost" }];
    respond(JSON.stringify({ detail }), 422, "Unprocessable Entity");
    const err = await errorOf(api.post("/auth/register", { email: "review@localhost" }));
    expect(err).toMatchObject({ status: 422, message: msg });
  });

  it("uses a string detail as-is", async () => {
    respond(JSON.stringify({ detail: "Email already registered" }), 409, "Conflict");
    const err = await errorOf(api.post("/auth/register", {}));
    expect(err).toMatchObject({ status: 409, message: "Email already registered" });
  });

  it.each([
    ["a JSON body without detail", "{}", "Internal Server Error", "Internal Server Error"],
    ["a non-JSON body", "<html>oops</html>", "Internal Server Error", "Internal Server Error"],
    ["no status text either (as over HTTP/2)", "", "", "Request failed (500)"],
  ])("falls back when detail is missing: %s", async (_case, body, statusText, expected) => {
    respond(body, 500, statusText);
    const err = await errorOf(api.get("/events"));
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 500, message: expected });
  });
});

describe("unauthorized handler (expired session)", () => {
  afterEach(() => setUnauthorizedHandler(null));

  it("fires on a 401 from a data request", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    respond(JSON.stringify({ detail: "Not authenticated" }), 401, "Unauthorized");
    await errorOf(api.get("/events"));
    expect(onUnauthorized).toHaveBeenCalledOnce();
  });

  it("fires on a 401 from a file upload", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    respond("", 401, "Unauthorized");
    const file = new File(["x"], "events.csv", { type: "text/csv" });
    await errorOf(uploadFile("/events/import.csv", file));
    expect(onUnauthorized).toHaveBeenCalledOnce();
  });

  it("does not fire on the session probe (/auth/me) 401", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    respond(JSON.stringify({ detail: "Not authenticated" }), 401, "Unauthorized");
    await errorOf(api.get("/auth/me"));
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("does not fire on a failed login (/auth/login) 401", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    respond(JSON.stringify({ detail: "Invalid credentials" }), 401, "Unauthorized");
    await errorOf(api.post("/auth/login", { email: "x", password: "y" }));
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("does not fire on non-401 errors", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    respond(JSON.stringify({ detail: "boom" }), 500, "Internal Server Error");
    await errorOf(api.get("/events"));
    expect(onUnauthorized).not.toHaveBeenCalled();
  });
});

describe("uploadFile error messages", () => {
  it("reads a 422 detail list the same way", async () => {
    const detail = [{ type: "missing", loc: ["body", "file"], msg: "Field required" }];
    respond(JSON.stringify({ detail }), 422, "Unprocessable Entity");
    const file = new File(["title,start_at,end_at\n"], "events.csv", { type: "text/csv" });
    const err = await errorOf(uploadFile("/events/import.csv", file));
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 422, message: "Field required" });
  });

  it("uses a string detail as-is", async () => {
    respond(JSON.stringify({ detail: "File must be UTF-8 text" }), 400, "Bad Request");
    const file = new File(["x"], "events.csv", { type: "text/csv" });
    const err = await errorOf(uploadFile("/events/import.csv", file));
    expect(err).toMatchObject({ status: 400, message: "File must be UTF-8 text" });
  });
});
