import type { CaseSummary } from "../api/types";
import { dayNumber } from "./format";

export const DAYS_SHOWN = 16;
const MOST_DAYS_BACK = 9;

/** The first day of the board: the oldest case's, but never so far back that today is lost. */
export function firstDay(cases: readonly CaseSummary[], now: Date): number {
  const today = dayNumber(now);
  const received = cases.map((item) => dayNumber(new Date(item.received_at)));
  return Math.max(Math.min(today, ...received), today - MOST_DAYS_BACK);
}

/** The columns a case covers, from 1: the day it arrived to its deadline, or today if later. */
export function span(item: CaseSummary, first: number, now: Date): { from: number; to: number } {
  const deadline = dayNumber(new Date(item.deadline_at));
  const end = item.sla_band === "breached" ? Math.max(deadline, dayNumber(now)) : deadline;
  const column = (day: number) => Math.min(Math.max(day - first, 0), DAYS_SHOWN - 1) + 1;
  return { from: column(dayNumber(new Date(item.received_at))), to: column(end) };
}

/** Whether a case's reference, customer or amount contains what was typed. */
export function matches(item: CaseSummary, typed: string): boolean {
  const wanted = typed.trim().toLowerCase().replaceAll(",", "");
  return [item.reference, item.customer_reference, item.amount ?? ""].some((value) =>
    value.toLowerCase().includes(wanted),
  );
}
