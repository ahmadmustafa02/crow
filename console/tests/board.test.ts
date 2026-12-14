import { expect, test } from "vitest";

import type { CaseSummary } from "../src/api/types";
import { daysShown, isDayOff, matches, span } from "../src/lib/board";
import { dayNumber, duration, headline, money } from "../src/lib/format";

const CASE: CaseSummary = {
  id: "c1",
  reference: "CRW-000001",
  status: "awaiting_approval",
  customer_reference: "KP-CUS-10492",
  channel: "whatsapp",
  amount: "45000.00",
  rail: "onelink_ibft",
  sender_institution: "KESTREL",
  beneficiary_institution: "HBL",
  labels: ["stuck"],
  tier: 1,
  sla_category: "category_b",
  received_at: "2026-10-20T06:15:00Z",
  closed_at: null,
  deadline_at: "2026-10-29T18:59:00Z",
  sla_band: "critical",
  remaining_seconds: 35_940,
};
const NOW = new Date("2026-10-29T09:00:00Z");

test("days follow Pakistan time, not UTC", () => {
  expect(dayNumber(new Date("2026-10-20T19:30:00Z"))).toBe(
    dayNumber(new Date("2026-10-21T06:00:00Z")),
  );
});

test("a case covers the days from its arrival to its deadline", () => {
  const days = daysShown([CASE], NOW);

  expect(days.count).toBe(10);
  const { from, to, passed } = span(CASE, days, NOW);
  expect([from, to]).toEqual([0, 100]);
  expect(passed).toBeCloseTo(((9 + 14 / 24) / 10) * 100);
});

test("the board reaches the last deadline", () => {
  const later: CaseSummary = { ...CASE, id: "c2", deadline_at: "2026-11-05T18:59:00Z" };
  const days = daysShown([CASE, later], NOW);

  expect(days.count).toBe(17);
  expect(span(later, days, NOW).to).toBe(100);
  expect(span(CASE, days, NOW).to).toBeCloseTo((10 / 17) * 100);
});

test("weekends and public holidays are days off", () => {
  const isOff = (date: string) => isDayOff(dayNumber(new Date(`${date}T09:00:00Z`)));

  expect(["2026-12-24", "2026-12-25", "2026-12-26", "2026-12-28"].map(isOff)).toEqual([
    false,
    true,
    true,
    false,
  ]);
});

test("a breached case runs on to today, and an old one is cut off at the edge", () => {
  const breached: CaseSummary = {
    ...CASE,
    received_at: "2026-09-01T06:00:00Z",
    deadline_at: "2026-10-27T18:59:00Z",
    sla_band: "breached",
  };

  const { from, to } = span(breached, daysShown([breached], NOW), NOW);
  expect([from, to]).toEqual([0, 100]);
});

test("search covers the reference, the customer and the amount", () => {
  expect(matches(CASE, "crw-000001")).toBe(true);
  expect(matches(CASE, " 10492 ")).toBe(true);
  expect(matches(CASE, "45,000")).toBe(true);
  expect(matches(CASE, "raast")).toBe(false);
});

test("amounts and times read as they do on the screens", () => {
  expect(money("1128500.50")).toBe("PKR 1,128,500.50");
  expect(duration(35_940)).toBe("9h 59m");
  expect(duration(-136_800)).toBe("1d 14h");
  expect(headline(CASE)).toBe("PKR 45,000 to HBL hasn’t arrived");
});
