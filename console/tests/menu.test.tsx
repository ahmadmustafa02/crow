import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { CaseSummary, User } from "../src/api/types";
import { App } from "../src/App";
import { SessionContext } from "../src/auth/session";

const make = (number: number, status: CaseSummary["status"]): CaseSummary => ({
  id: `c${number}`,
  reference: `CRW-00000${number}`,
  status,
  customer_reference: "KP-CUS-10492",
  channel: "whatsapp",
  amount: "45000.00",
  rail: "onelink_ibft",
  sender_institution: "KESTREL",
  beneficiary_institution: "HBL",
  labels: [],
  tier: 1,
  sla_category: "category_b",
  received_at: new Date().toISOString(),
  closed_at: null,
  deadline_at: new Date(Date.now() + 3 * 86_400_000).toISOString(),
  sla_band: "normal",
  remaining_seconds: 200_000,
});
const OPEN = [
  make(1, "awaiting_approval"),
  make(2, "awaiting_approval"),
  make(3, "awaiting_senior_approval"),
  make(4, "manual_handling"),
];
const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (path) => {
    if (String(path).endsWith("/demo")) return Response.json({ is_enabled: false });
    if (String(path).endsWith("show=open")) return Response.json(OPEN);
    return Response.json([{ ...make(5, "resolved"), closed_at: new Date().toISOString() }]);
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

function open(role: User["role"]) {
  const user: User = { id: "u1", name: "Hira Javed", email: "h@example.com", role };
  render(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
        <SessionContext.Provider value={{ user, isActive: true, signOut: async () => {} }}>
          <App />
        </SessionContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}
const onBoard = () => OPEN.filter(({ reference }) => screen.queryAllByText(reference).length > 0);

test("the menu counts the cases and shows only those asked for", async () => {
  open("officer");

  await userEvent.click(await screen.findByRole("link", { name: "Waiting for you 2" }));
  expect(onBoard().map(({ id }) => id)).toEqual(["c1", "c2"]);

  await userEvent.click(screen.getByRole("link", { name: "Needs a person 1" }));
  expect(onBoard().map(({ id }) => id)).toEqual(["c4"]);

  await userEvent.click(screen.getByRole("link", { name: "Finished" }));
  expect(await screen.findByText("CRW-000005")).toBeTruthy();
  expect(onBoard()).toEqual([]);

  await userEvent.click(screen.getByRole("link", { name: "All open cases 4" }));
  expect(onBoard()).toHaveLength(4);
});

test("a senior approver sees what waits for the second approval", async () => {
  open("senior_approver");

  await userEvent.click(await screen.findByRole("link", { name: "Waiting for you 1" }));
  expect(onBoard().map(({ id }) => id)).toEqual(["c3"]);
});

test("an administrator is offered no cases and asks for none", () => {
  open("administrator");

  expect(screen.getByRole("link", { name: "System" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: /cases/ })).toBeNull();
  expect(fetchMock.mock.calls.filter(([path]) => String(path).includes("/cases"))).toEqual([]);
});
