import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { ControlRoom, IncidentStatus, MovingPayment, User } from "../src/api/types";
import { App } from "../src/App";
import { SessionContext } from "../src/auth/session";
import { shortMoney, spell, tell } from "../src/lib/incident";
import { BANKS, RAILS, placeDots } from "../src/lib/routeMap";

const NOW = Date.parse("2026-12-15T07:30:00Z");
const ago = (seconds: number) => new Date(NOW - seconds * 1000).toISOString();

const moving = (sentAgo: number, answeredAgo: number | null = null): MovingPayment => ({
  id: `p${sentAgo}`,
  rail: "onelink_ibft",
  bank: "HBL",
  amount: "20007.00",
  sent_at: ago(sentAgo),
  answered_at: answeredAgo === null ? null : ago(answeredAgo),
});

const room = (changes: Partial<ControlRoom> = {}): ControlRoom => ({
  now: ago(0),
  routes: BANKS.flatMap((bank) =>
    RAILS.map((rail) => ({
      rail,
      bank,
      is_silent: false,
      usual_seconds: 2,
      limit_seconds: 12,
      last_answers: [true, true],
    })),
  ),
  moving: [],
  per_minute: 80,
  volumes: [
    { starts_at: ago(20), answered: 9, waiting: 1, late: 0 },
    { starts_at: ago(10), answered: 10, waiting: 0, late: 0 },
  ],
  incident: null,
  past: [],
  ...changes,
});

const incident = (changes: Partial<IncidentStatus> = {}): IncidentStatus => ({
  id: "i1",
  reference: "INC-0001",
  rails: ["onelink_ibft"],
  banks: ["HBL"],
  is_whole_bank: false,
  is_whole_rail: false,
  started_at: ago(60),
  noticed_at: ago(35),
  answering_since: null,
  recovered_at: null,
  payments: 6,
  waiting: 6,
  waiting_amount: 1_100_000,
  amount: 1_100_000,
  arrived: 0,
  not_arrived: 0,
  complaints: 0,
  first_complaint_at: null,
  notices: [
    {
      id: "n1",
      kind: "delay",
      content: "Your transfer is delayed.",
      content_hash: "a".repeat(64),
      approved_at: null,
      approved_by: null,
      recipients: 6,
    },
  ],
  ...changes,
});

const withSilentRoute = (changes: Partial<IncidentStatus> = {}): ControlRoom => {
  const base = room({ incident: incident(changes) });
  const routes = base.routes.map((route) =>
    route.bank === "HBL" && route.rail === "onelink_ibft"
      ? { ...route, is_silent: true, last_answers: [true, false] }
      : route,
  );
  return { ...base, routes };
};

test("all is calm while the banks answer", () => {
  const story = tell(room());

  expect(story.mood).toBe("calm");
  expect(story.numbers.map(({ value }) => value)).toEqual(["80", "2.0 s", "95%"]);
  expect(tell(room({ per_minute: 0 })).title).toBe("Nothing is on its way.");
});

test("several late payments on one route are a first sign", () => {
  const late = [moving(9), moving(8), moving(7)];

  expect(tell(room({ moving: late })).title).toBe("HBL has gone quiet.");
  expect(tell(room({ moving: late.slice(1) })).mood).toBe("calm");
  expect(tell(room({ moving: [...late.slice(1), moving(6, 1)] })).mood).toBe("calm");
});

test("an incident is named as narrowly as the answers allow", () => {
  const story = tell(withSilentRoute());
  expect(story.title).toBe("HBL does not answer on 1LINK.");
  expect(story.text).toBe(
    "Raast to HBL still works, and so do the other banks. Only this route is down.",
  );

  // Nothing is claimed about routes whose latest payment has no answer.
  const unsure = withSilentRoute();
  unsure.routes = unsure.routes.map((route) => ({ ...route, last_answers: [false] }));
  expect(tell(unsure).text).toBe("The payments leave, but nobody confirms them.");

  expect(tell(withSilentRoute({ is_whole_bank: true, rails: RAILS })).title).toBe(
    "HBL does not answer at all.",
  );
  expect(tell(withSilentRoute({ is_whole_rail: true, banks: BANKS })).title).toBe(
    "No bank answers on 1LINK.",
  );
});

test("the first complaint is compared with the moment Crow noticed", () => {
  const complaint = (seconds: number) =>
    tell(withSilentRoute({ complaints: 1, first_complaint_at: ago(seconds) })).steps.at(-1)?.text;

  expect(complaint(5)).toBe("The first complaint came 30 seconds after Crow noticed");
  expect(complaint(50)).toBe("A customer complained before Crow noticed");
});

test("the end says whether every payment arrived", () => {
  const over = { recovered_at: ago(1), answering_since: ago(5), waiting: 0 };

  const good = tell(room({ incident: incident({ ...over, arrived: 6 }) }));
  expect(good.title).toBe("HBL on 1LINK is back. No payment was lost.");
  expect(good.steps.map(({ text }) => text)).toContain(
    "Nobody approved the message, so none was sent",
  );

  const bad = tell(
    room({ incident: incident({ ...over, arrived: 4, not_arrived: 1, waiting: 1 }) }),
  );
  const rail = incident({ ...over, arrived: 6, is_whole_rail: true, banks: BANKS });
  expect(tell(room({ incident: rail })).title).toBe("1LINK is back. No payment was lost.");
  expect(bad.title).toBe("HBL on 1LINK is back. 2 payments did not arrive.");
});

test("amounts and times are short", () => {
  expect([950, 45_400, 999_900, 1_140_000].map(shortMoney)).toEqual([
    "PKR 950",
    "PKR 45K",
    "PKR 1.0M",
    "PKR 1.1M",
  ]);
  expect([0.4, 24, 180, 5400].map(spell)).toEqual([
    "1 second",
    "24 seconds",
    "3 minutes",
    "1h 30m",
  ]);
});

test("payments without an answer wait at the bank in the order they were sent", () => {
  const dots = placeDots([moving(30), moving(20), moving(10), moving(9), moving(1)], NOW, () => 12);

  expect(dots.map(({ kind }) => kind)).toEqual(["overdue", "overdue", "slow", "slow", "onelink"]);
  // Three abreast, so the fourth stands behind the first.
  expect(dots[3]?.x).toBeLessThan(dots[0]?.x ?? 0);
});

test("answered payments leave the map, and future ones are not on it yet", () => {
  expect(placeDots([moving(5, 2), moving(-3)], NOW, () => 12)).toEqual([]);
  expect(placeDots([{ ...moving(5), bank: "OTHER" }], NOW, () => 12)).toEqual([]);
});

const fetchMock = vi.fn<typeof fetch>();
beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
});
afterEach(cleanup);

function open(role: User["role"], shown: ControlRoom) {
  const traffic = { is_running: true, stops_at: ago(-600), silenced: [] };
  fetchMock.mockImplementation(async (path, options) => {
    const url = String(path);
    if (url.includes("/approve")) {
      const [notice] = shown.incident?.notices ?? [];
      const approved = { ...notice, approved_at: ago(0), approved_by: "Hira Javed" };
      return Response.json({ ...shown, incident: { ...shown.incident, notices: [approved] } });
    }
    if (url.endsWith("/control-room")) return Response.json(shown);
    if (url.endsWith("/demo/traffic")) {
      return Response.json(
        options?.body ? { ...traffic, ...JSON.parse(String(options.body)) } : traffic,
      );
    }
    if (url.endsWith("/demo")) return Response.json({ is_enabled: true });
    if (url.includes("/agents/")) return Response.json({ is_paused: false });
    return Response.json([]);
  });
  const user: User = { id: "u1", name: "Hira Javed", email: "h@example.com", role };
  render(
    <MemoryRouter initialEntries={["/control-room"]}>
      <QueryClientProvider client={new QueryClient()}>
        <SessionContext.Provider value={{ user, isActive: false, signOut: async () => {} }}>
          <App />
        </SessionContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}
const bodyOf = (path: string) => {
  const call = fetchMock.mock.calls.find(
    ([url, options]) => url === `/api${path}` && options?.body,
  );
  return JSON.parse(String(call?.[1]?.body)) as unknown;
};

test("an officer approves the message that is on the screen", async () => {
  open("officer", withSilentRoute());

  expect(await screen.findByText("Your transfer is delayed.")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Approve for 6 customers" }));

  expect(
    await screen.findByText("Hira Javed approved, 6 customers told that it is delayed"),
  ).toBeTruthy();
  expect(bodyOf("/control-room/messages/n1/approve")).toEqual({ content_hash: "a".repeat(64) });
});

test("a compliance manager sees the incident but decides nothing", async () => {
  open("compliance_manager", withSilentRoute());

  expect(await screen.findByText("An officer has to approve this message.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
  expect(screen.queryByRole("region", { name: "Simulator" })).toBeNull();
});

test("a bank is silenced on one rail at a time", async () => {
  open("officer", room());

  await userEvent.click(await screen.findByRole("button", { name: "HBL on 1LINK" }));

  expect(bodyOf("/demo/traffic")).toEqual({
    is_running: true,
    silenced: [{ rail: "onelink_ibft", bank: "HBL" }],
  });
});
