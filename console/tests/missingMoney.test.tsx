import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Check, FileDifference, User } from "../src/api/types";
import { App } from "../src/App";
import { SessionContext } from "../src/auth/session";
import { cellOf, judge, layOut, ranked, spread } from "../src/lib/missingMoney";

const AT = "2026-12-14T20:01:00Z";

const difference = (changes: Partial<FileDifference> = {}): FileDifference => ({
  id: "d1",
  position: 3,
  kind: "missing",
  reference: "121400000001",
  bank: "HBL",
  sent_at: "2026-12-14T04:15:00Z",
  our_amount: "5000.00",
  file_amount: null,
  gap: "5000.00",
  claimed_in: null,
  case_id: null,
  ...changes,
});
const twice = difference({
  id: "d2",
  position: 9,
  kind: "paid_twice",
  file_amount: "7000.00",
  gap: "7000.00",
});
const found = difference({
  id: "d3",
  position: 1,
  kind: "found",
  file_amount: "90000.00",
  gap: "0.00",
});

const check = (changes: Partial<Check> = {}): Check => ({
  id: "c1",
  reference: "CHK-0001",
  rail: "onelink_ibft",
  day: "2026-12-14",
  checked_at: AT,
  payments: 1349,
  agreed: 1346,
  file_name: "1link.csv",
  checked_by: "Hira Javed",
  amount: "27619600.00",
  gap: "12000.00",
  differences: [found, difference(), twice],
  claim: "To the 1LINK settlement desk",
  claim_hash: "a".repeat(64),
  claimed_at: null,
  claimed_by: null,
  ...changes,
});

test("the largest amount comes first, and good news last", () => {
  expect(ranked(check()).map(({ id }) => id)).toEqual(["d2", "d1", "d3"]);
});

test("the verdict follows the claim", () => {
  const open = judge(check());
  expect([open.mood, open.title]).toEqual(["silent", "PKR 12,000 does not match."]);
  expect(open.numbers.map(({ value }) => value)).toEqual(["1,346", "2", "1"]);
  expect(open.claim).not.toBeNull();

  const sent = judge(check({ claimed_at: AT, claimed_by: "Hira Javed" }));
  expect([sent.mood, sent.title, sent.claim]).toEqual(["over", "1LINK has the claim.", null]);

  const again = { ...twice, claimed_in: "CHK-0001" };
  const second = judge(check({ reference: "CHK-0002", claim: null, differences: [again] }));
  expect(second.steps.at(-1)?.text).toBe("Already claimed in CHK-0001");

  const clean = judge(check({ claim: null, differences: [] }));
  expect([clean.mood, clean.title]).toEqual(["over", "Nothing is missing."]);
});

test("every payment has its own square", () => {
  for (const [count, aspect] of [
    [1, 4],
    [60, 1],
    [1349, 5],
  ] as const) {
    const grid = layOut(count, aspect);
    const cells = Array.from({ length: count }, (_, index) => cellOf(index, grid));
    expect(new Set(cells.map(({ x, y }) => `${x} ${y}`)).size).toBe(count);
    expect(cells.every(({ x, y }) => x < grid.columns && y < grid.rows)).toBe(true);
  }
});

test("marks do not cover each other", () => {
  const grid = layOut(1349, 5);
  const marks = spread([cellOf(0, grid), cellOf(0, grid), cellOf(1, grid), cellOf(40, grid)], grid);
  marks.forEach((a, index) => {
    for (const b of marks.slice(index + 1)) {
      expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(2 * grid.radius * 0.95);
    }
  });
});

const fetchMock = vi.fn<typeof fetch>();
beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

function open(role: User["role"], stored: Check[]) {
  fetchMock.mockImplementation(async (path, options) => {
    const url = String(path);
    const latest = stored[0];
    if (url.endsWith("/claim")) {
      stored = [{ ...check(), claimed_at: AT, claimed_by: "Hira Javed" }];
      return Response.json(stored[0]);
    }
    if (url.endsWith("/reconciliations") && options?.method === "POST") {
      const { content } = JSON.parse(String(options.body)) as { content: string };
      if (content === "wrong") {
        return Response.json({ detail: "line 2: the amount is not valid" }, { status: 422 });
      }
      stored = [check()];
      return Response.json(stored[0], { status: 201 });
    }
    if (url.endsWith("/reconciliations")) return Response.json(stored);
    if (url.includes("/reconciliations/")) return Response.json(latest);
    if (url.endsWith("/demo")) return Response.json({ is_enabled: false });
    if (url.endsWith("/agents")) return Response.json({ is_paused: false, reason: null });
    return Response.json([]);
  });
  const user = { id: "u1", name: "Hira Javed", email: "hira@example.com", role } as User;
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <SessionContext.Provider value={{ user, isActive: true, signOut: async () => {} }}>
        <MemoryRouter initialEntries={["/missing-money"]}>
          <App />
        </MemoryRouter>
      </SessionContext.Provider>
    </QueryClientProvider>,
  );
}

const csv = (content: string) => new File([content], "1link.csv", { type: "text/csv" });

test("an officer gives a file, sees what is off and approves the claim", async () => {
  open("officer", []);
  await screen.findByText("Give me the rail’s file.");

  await userEvent.upload(
    await screen.findByLabelText("Choose a file", { selector: "input" }),
    csv("ok"),
  );

  // The crow speaks after the comparison has been shown.
  await screen.findByText("I am comparing them.");
  await screen.findByText("PKR 12,000 does not match.", undefined, { timeout: 4000 });
  const [, first] = screen.getAllByRole("row");
  expect(within(first as HTMLElement).getByText("2 × PKR 7,000")).toBeTruthy();

  await userEvent.click(screen.getByRole("button", { name: "Approve the claim to 1LINK" }));

  await screen.findByText("1LINK has the claim.");
  const claim = fetchMock.mock.calls.find(([path]) => String(path).endsWith("/claim"));
  expect(claim?.[1]?.body).toBe(JSON.stringify({ claim_hash: "a".repeat(64) }));
});

test("a file that cannot be read says why, and the last result stays", async () => {
  open("officer", [check()]);
  await screen.findByText("PKR 12,000 does not match.");

  await userEvent.upload(
    screen.getByLabelText("Check another file", { selector: "input" }),
    csv("wrong"),
  );

  await screen.findByText("Line 2: the amount is not valid");
  expect(screen.getByText("PKR 12,000 does not match.")).toBeTruthy();
});

test("a compliance manager reads the claim but cannot send it", async () => {
  open("compliance_manager", [check()]);

  await screen.findByText("An officer has to approve this claim.");
  expect(screen.queryByRole("button", { name: /Approve|Check another/ })).toBeNull();
});
