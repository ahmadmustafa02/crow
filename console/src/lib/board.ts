import type { CaseSummary, User } from "../api/types";
import { dayNumber } from "./format";

const DAY_MS = 86_400_000;
const PAKISTAN_MS = 5 * 3_600_000;
const FEWEST_DAYS = 10;
const MOST_DAYS = 24;
const MOST_DAYS_BACK = 9;

// Only those still to come. The deadlines themselves come from app/sla/calendar.py.
const HOLIDAYS = new Set([Date.parse("2026-12-25") / DAY_MS]);

export interface Days {
  first: number;
  count: number;
}

/** The days on the board: from the oldest case, but never so far back that today is lost, to the
 * last deadline. */
export function daysShown(cases: readonly CaseSummary[], now: Date): Days {
  const today = dayNumber(now);
  const received = cases.map((item) => dayNumber(new Date(item.received_at)));
  const deadlines = cases.map((item) => dayNumber(new Date(item.deadline_at)));
  const first = Math.max(Math.min(today, ...received), today - MOST_DAYS_BACK);
  const last = Math.max(today, ...deadlines);
  return { first, count: Math.min(Math.max(last - first + 1, FEWEST_DAYS), MOST_DAYS) };
}

/** Where a case's bar starts and ends, and how much of it has passed, in percent.
 *
 * It covers the whole days from its arrival to its deadline, or to today if that is later. */
export function span(
  item: CaseSummary,
  { first, count }: Days,
  now: Date,
): { from: number; to: number; passed: number } {
  const deadline = dayNumber(new Date(item.deadline_at));
  const end = item.sla_band === "breached" ? Math.max(deadline, dayNumber(now)) : deadline;
  const place = (day: number) => (Math.min(Math.max(day - first, 0), count) / count) * 100;
  const from = place(dayNumber(new Date(item.received_at)));
  const to = place(end + 1);
  const at = place((now.getTime() + PAKISTAN_MS) / DAY_MS);
  return { from, to, passed: Math.min(Math.max(((at - from) / (to - from)) * 100, 0), 100) };
}

const VIEWS = ["all", "waiting", "person", "finished"] as const;
export type View = (typeof VIEWS)[number];

/** Which cases the address asks for, e.g. ``/?show=waiting``. */
export const viewOf = (params: URLSearchParams): View =>
  VIEWS.find((view) => view === params.get("show")) ?? "all";

/** Whether an open case belongs in a view. Waiting means waiting for this person's approval. */
export function inView(item: CaseSummary, view: View, user: User): boolean {
  if (view === "person") return item.status === "manual_handling";
  if (view === "waiting") {
    const status =
      user.role === "senior_approver" ? "awaiting_senior_approval" : "awaiting_approval";
    return item.status === status;
  }
  return true;
}

/** Whether the deadline clock stands still on a day. */
export function isDayOff(day: number): boolean {
  return [0, 6].includes(new Date(day * DAY_MS).getUTCDay()) || HOLIDAYS.has(day);
}

/** Whether a case's reference, customer or amount contains what was typed. */
export function matches(item: CaseSummary, typed: string): boolean {
  const wanted = typed.trim().toLowerCase().replaceAll(",", "");
  return [item.reference, item.customer_reference, item.amount ?? ""].some((value) =>
    value.toLowerCase().includes(wanted),
  );
}
