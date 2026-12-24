import assert from "node:assert/strict";
import test from "node:test";
import worker from "./worker.js";

const testEnv = { GITHUB_TOKEN: "mock-value-for-offline-test" };

test("dispatches the Radar workflow on main with dry_run disabled", async (t) => {
  const fetchMock = t.mock.method(globalThis, "fetch", async () => new Response(null, { status: 204 }));
  const log = t.mock.method(console, "log", () => {});
  const error = t.mock.method(console, "error", () => {});

  await worker.scheduled({}, testEnv);

  assert.equal(fetchMock.mock.callCount(), 1);
  const [url, request] = fetchMock.mock.calls[0].arguments;
  assert.equal(url, "https://api.github.com/repos/A36-Labs/a36-radar/actions/workflows/radar.yml/dispatches");
  assert.equal(request.method, "POST");
  assert.equal(request.redirect, "manual");
  assert.deepEqual(request.headers, {
    Accept: "application/vnd.github+json",
    Authorization: `Bearer ${testEnv.GITHUB_TOKEN}`,
    "Content-Type": "application/json",
    "User-Agent": "a36-radar-dispatcher",
    "X-GitHub-Api-Version": "2022-11-28",
  });
  assert.deepEqual(JSON.parse(request.body), { ref: "main", inputs: { dry_run: false } });
  assert.equal(log.mock.callCount(), 0);
  assert.equal(error.mock.callCount(), 0);
});

test("logs only the HTTP status on a rejected dispatch", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response(testEnv.GITHUB_TOKEN, { status: 403 }));
  const log = t.mock.method(console, "log", () => {});
  const error = t.mock.method(console, "error", () => {});

  await worker.scheduled({}, testEnv);

  assert.deepEqual(error.mock.calls.map((call) => call.arguments), [[403]]);
  assert.equal(log.mock.callCount(), 0);
});

test("logs a generic message and does not retry when fetch throws", async (t) => {
  const fetchMock = t.mock.method(globalThis, "fetch", async () => {
    throw new Error(testEnv.GITHUB_TOKEN);
  });
  const log = t.mock.method(console, "log", () => {});
  const error = t.mock.method(console, "error", () => {});

  await worker.scheduled({}, testEnv);

  assert.equal(fetchMock.mock.callCount(), 1);
  assert.deepEqual(error.mock.calls.map((call) => call.arguments), [["GitHub workflow dispatch request failed"]]);
  assert.equal(log.mock.callCount(), 0);
});

test("does not dispatch when GITHUB_TOKEN is unset", async (t) => {
  const fetchMock = t.mock.method(globalThis, "fetch", async () => {
    assert.fail("Unexpected fetch");
  });
  const error = t.mock.method(console, "error", () => {});

  await worker.scheduled({}, {});

  assert.equal(fetchMock.mock.callCount(), 0);
  assert.deepEqual(error.mock.calls.map((call) => call.arguments), [["GITHUB_TOKEN is not configured"]]);
});
