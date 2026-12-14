import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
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
// The test browser cannot scroll.
Element.prototype.scrollIntoView ??= () => {};

const RUNNING = { is_paused: false, reason: null, changed_at: null };
const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (path) => {
    if (String(path).includes("/agents/")) return Response.json(RUNNING);
    if (String(path).includes("/audit/")) return Response.json({ is_valid: true });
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
const link = (menu: string, name: string) =>
  within(screen.getByRole("navigation", { name: menu })).getByRole("link", { name });
const listed = () =>
  within(screen.getByRole("table"))
    .getAllByRole("link")
    .map((item) => item.textContent);

test("the menu opens the lists, and the filters show only the cases asked for", async () => {
  open("officer");

  await userEvent.click(await screen.findByRole("button", { name: "Waiting for you 2" }));
  expect(listed()).toEqual(["CRW-000001", "CRW-000002"]);

  await userEvent.click(screen.getByRole("button", { name: "All open 4" }));
  expect(listed()).toHaveLength(4);

  await userEvent.click(link("Main", "Manual review 1"));
  expect(listed()).toEqual(["CRW-000004"]);

  await userEvent.click(link("Shortcuts", "Finished"));
  await waitFor(() => expect(listed()).toEqual(["CRW-000005"]));
});

test("nothing is said about the cases before they have loaded", async () => {
  let answer = () => {};
  const isAnswered = new Promise<void>((resolve) => (answer = resolve));
  const reply = fetchMock.getMockImplementation();
  fetchMock.mockImplementation(async (...request) => {
    await isAnswered;
    return reply?.(...request) ?? Response.error();
  });
  open("officer");

  expect(screen.queryByText(/No case|Nothing is waiting/)).toBeNull();
  expect(screen.getByRole("button", { name: "All open" })).toBeTruthy();

  answer();
  expect(await screen.findByRole("button", { name: "All open 4" })).toBeTruthy();
});

test("the search field at the top finds a case from any page", async () => {
  open("officer");
  await userEvent.click(await screen.findByRole("link", { name: "Manual review 1" }));

  await userEvent.type(screen.getByRole("textbox", { name: "Find a case" }), "000003{Enter}");

  expect(listed()).toEqual(["CRW-000003"]);
});

test("a senior approver sees what waits for the second approval", async () => {
  open("senior_approver");

  await userEvent.click(await screen.findByRole("button", { name: "Waiting for you 1" }));
  expect(listed()).toEqual(["CRW-000003"]);
});

test("pausing the agents needs a reason, and only an administrator restarts them", async () => {
  open("senior_approver");
  await screen.findByRole("navigation", { name: "Main" });
  await userEvent.click(link("Main", "Agent control"));
  await userEvent.click(await screen.findByRole("switch", { name: "Kill switch" }));
  const pause = screen.getByRole<HTMLButtonElement>("button", { name: "Pause agents" });
  expect(pause.disabled).toBe(true);

  fetchMock.mockImplementation(async () =>
    Response.json({ is_paused: true, reason: "Wrong findings", changed_at: null }),
  );
  await userEvent.type(screen.getByRole("textbox", { name: /Why/ }), "Wrong findings");
  await userEvent.click(pause);

  expect((await screen.findByRole("status")).textContent).toContain("Wrong findings");
  const call = fetchMock.mock.calls.find(([path]) => path === "/api/agents/pause");
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({ reason: "Wrong findings" });
  expect(screen.getByRole<HTMLButtonElement>("switch").disabled).toBe(true);
});

test("an administrator is offered no cases and asks for none", async () => {
  open("administrator");
  await screen.findByRole("navigation", { name: "Main" });

  expect(link("Main", "Agent control")).toBeTruthy();
  expect(screen.queryByRole("link", { name: /Queue|Manual review|Finished/ })).toBeNull();
  expect(fetchMock.mock.calls.filter(([path]) => String(path).includes("/cases"))).toEqual([]);
});
