import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Analytics, User } from "../src/api/types";
import { App } from "../src/App";
import { SessionContext } from "../src/auth/session";

const FIGURES: Analytics = {
  since: "2026-11-13T00:00:00Z",
  cases: { received: 5, linked: 4, diagnosed: 4 },
  failures: [
    { label: "stuck", cases: 3 },
    { label: "reversed", cases: 0 },
    { label: "credited_late", cases: 0 },
    { label: "duplicate", cases: 1 },
    { label: "no_fault", cases: 1 },
  ],
  rails: [
    { rail: "onelink_ibft", cases: 3, payments: 10, stuck_payments: 2 },
    { rail: "raast", cases: 1, payments: 4, stuck_payments: 0 },
    { rail: "wallet", cases: 0, payments: 0, stuck_payments: 0 },
  ],
  stages: [
    { stage: "finding", cases: 4, median_seconds: 42.4, p90_seconds: 90 },
    { stage: "draft", cases: 3, median_seconds: 65, p90_seconds: 130 },
    { stage: "approval", cases: 1, median_seconds: 5400, p90_seconds: 5400 },
    { stage: "resolution", cases: 0, median_seconds: null, p90_seconds: null },
  ],
};

const fetchMock = vi.fn<typeof fetch>();
beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (path) =>
    Response.json(String(path).includes("/analytics") ? FIGURES : []),
  );
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

function open(role: User["role"]) {
  const user: User = { id: "u1", name: "Someone", email: "s@example.com", role };
  render(
    <MemoryRouter initialEntries={["/analytics"]}>
      <QueryClientProvider client={new QueryClient()}>
        <SessionContext.Provider value={{ user, isActive: true, signOut: async () => {} }}>
          <App />
        </SessionContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}
async function row(name: string) {
  const header = await screen.findByRole("rowheader", { name });
  const cells = within(header.parentElement as HTMLElement).getAllByRole("cell");
  return cells.map((cell) => cell.textContent);
}

test("every figure is there to read, not only as a bar", async () => {
  open("compliance_manager");

  expect(await row("Stuck")).toEqual(["3", "75%"]);
  expect(await row("1LINK")).toEqual(["3", "2 of 10"]);
  expect(await row("Finding")).toEqual(["42s", "1m", "4"]);
  expect(await row("Approval")).toEqual(["1h 30m", "1h 30m", "1"]);
  expect(await row("Resolution")).toEqual(["–", "–", "0"]);
});

test("choosing a period asks for its figures", async () => {
  open("senior_approver");

  await userEvent.selectOptions(await screen.findByLabelText("Period"), "Last 90 days");

  expect(fetchMock.mock.calls.map(([path]) => path)).toContain("/api/analytics?days=90");
});

test("officers and administrators are not offered analytics", () => {
  for (const role of ["officer", "administrator"] as const) {
    open(role);
    expect(screen.queryByRole("link", { name: "Analytics" })).toBeNull();
    expect(screen.getByText("Nothing to show here")).toBeTruthy();
    cleanup();
  }
  expect(fetchMock.mock.calls.filter(([path]) => String(path).includes("analytics"))).toEqual([]);
});
