/** What the crow says about a settlement file, from the check's data. */

import type { Check, DifferenceKind, FileDifference, Rail } from "../api/types";
import type { Mood, Step } from "./incident";
import { money, words } from "./format";

export const CLAIMED_RAILS: Rail[] = ["onelink_ibft", "raast"];

export interface Verdict {
  mood: Mood;
  title: string;
  text: string;
  numbers: { value: string; name: string }[];
  steps: Step[];
  /** The claim that waits for a person. */
  claim: string | null;
}

const COUNT = new Intl.NumberFormat("en-GB");
const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", timeZone: "UTC" });

/** e.g. 1,340. */
export const grouped = (value: number) => COUNT.format(value);

const payments = (value: number) => `${grouped(value)} ${value === 1 ? "payment" : "payments"}`;

/** A date without a time, e.g. 14 December. */
export const dayName = (day: string) => DAY.format(new Date(`${day}T00:00:00Z`));

/** Found payments are good news: the money is where it should be. */
export const isOff = ({ kind }: FileDifference) => kind !== "found";

/** The largest amounts first, and good news last. The number of a payment is its place here. */
export const ranked = (check: Check): FileDifference[] =>
  [...check.differences].sort(
    (a, b) =>
      Number(isOff(b)) - Number(isOff(a)) ||
      Number(b.gap) - Number(a.gap) ||
      a.position - b.position,
  );

export function explain(kind: DifferenceKind, rail: Rail): string {
  const name = words(rail);
  return {
    missing: `Not in ${name}’s file`,
    unknown: "We never sent it",
    paid_twice: `Twice in ${name}’s file`,
    wrong_amount: "The amounts differ",
    refunded: "It failed, but they say it was paid",
    found: "It did arrive. We never got the answer",
  }[kind];
}

export function judge(check: Check): Verdict {
  const rail = words(check.rail);
  const off = check.differences.filter(isOff);
  const found = check.differences.length - off.length;
  const isOpen = check.claim !== null && check.claimed_at === null;
  const earlier = off.find(({ claimed_in }) => claimed_in && claimed_in !== check.reference);
  return {
    mood: isOpen ? "silent" : "over",
    title: titleOf(check, off.length, isOpen),
    text:
      off.length === 0
        ? `Our records and ${rail}’s file say the same.`
        : `${payments(off.length)} of ${dayName(check.day)} ${off.length === 1 ? "differs" : "differ"} between our records and ${rail}’s file.`,
    numbers: [
      { value: grouped(check.agreed), name: "agree" },
      { value: grouped(off.length), name: off.length === 1 ? "is wrong" : "are wrong" },
      { value: grouped(found), name: "found" },
    ],
    steps: [
      {
        key: "compared",
        state: "done",
        text: `Compared ${payments(check.payments)}`,
        at: check.checked_at,
      },
      ...(found > 0
        ? [
            {
              key: "found",
              state: "done" as const,
              text: `Found ${payments(found)} we had no answer for`,
              at: null,
            },
          ]
        : []),
      ...(check.claim === null ? [] : [claimStep(check, rail)]),
      ...(earlier
        ? [
            {
              key: "earlier",
              state: "fact" as const,
              text: `${check.claim === null ? "Already" : "Some were already"} claimed in ${earlier.claimed_in}`,
              at: null,
            },
          ]
        : []),
    ],
    claim: isOpen ? check.claim : null,
  };
}

function titleOf(check: Check, off: number, isOpen: boolean): string {
  if (off === 0) return "Nothing is missing.";
  if (isOpen) return `${money(check.gap)} does not match.`;
  return `${words(check.rail)} has the claim.`;
}

function claimStep(check: Check, rail: string): Step {
  return check.claimed_at === null
    ? { key: "claim", state: "waiting", text: "Wrote a claim. It needs your approval", at: null }
    : {
        key: "claim",
        state: "done",
        text: `${check.claimed_by ?? "Someone"} approved the claim to ${rail}`,
        at: check.claimed_at,
      };
}

export interface Point {
  x: number;
  y: number;
}

export interface Grid {
  columns: number;
  rows: number;
  /** The size of a numbered mark, in squares. */
  radius: number;
}

const radiusFor = (rows: number) => Math.max(0.85, rows / 15);

/**
 * Arrange squares in columns, so that they fill a frame as well as they can. There is room for
 * a mark on every side.
 */
export function layOut(count: number, aspect: number): Grid {
  let best = { columns: count, rows: 1, radius: radiusFor(1) };
  let largest = 0;
  for (let rows = 1; rows <= count; rows++) {
    const radius = radiusFor(rows);
    const columns = Math.ceil(count / rows);
    const size = Math.min(aspect / (columns + 2 * radius), 1 / (rows + 2 * radius));
    if (size > largest) [best, largest] = [{ columns, rows, radius }, size];
  }
  return best;
}

/** From the top down and then to the right, so that time runs from left to right. */
export const cellOf = (position: number, { rows }: Grid): Point => ({
  x: Math.floor(position / rows),
  y: position % rows,
});

const SPREADING_ROUNDS = 60;

/** Move marks that cover each other apart, but keep them inside the grid. */
export function spread(points: Point[], { columns, rows, radius }: Grid): Point[] {
  const moved = points.map((point) => ({ ...point }));
  const apart = 2 * radius + 0.1;
  for (let round = 0; round < SPREADING_ROUNDS; round++) {
    let isDone = true;
    moved.forEach((a, index) => {
      for (const b of moved.slice(index + 1)) {
        const distance = Math.hypot(b.x - a.x, b.y - a.y);
        if (distance >= apart) continue;
        isDone = false;
        const push = (apart - distance) / 2;
        // Marks on the same spot have no direction between them, so pick one.
        const [dx, dy] =
          distance < 0.01 ? [1, 0] : [(b.x - a.x) / distance, (b.y - a.y) / distance];
        for (const [point, sign] of [
          [a, -1],
          [b, 1],
        ] as const) {
          point.x = Math.min(Math.max(point.x + sign * push * dx, 0), columns - 1);
          point.y = Math.min(Math.max(point.y + sign * push * dy, 0), rows - 1);
        }
      }
    });
    if (isDone) break;
  }
  return moved;
}

/** How long the two sides take to pass each other on the screen. */
export const SWEEP_MS = 1800;
