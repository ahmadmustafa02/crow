/** Where everything on the control room's map is, in the units of its drawing. */

import type { MovingPayment, Rail } from "../api/types";

export const RAILS: Rail[] = ["onelink_ibft", "raast"];
export const BANKS = ["HBL", "UBL", "MCB", "MEEZAN", "ALFALAH"];

export const bankTop = (bank: number) => 8 + bank * 87;
export const RAIL_Y = [140, 312];

type Point = readonly [number, number];
const STEPS = 100;

export interface Lane {
  path: string;
  length: number;
  points: Point[];
}

/** A smooth lane between two points, measured here because not every browser can. */
function lane(x1: number, y1: number, x2: number, y2: number): Lane {
  const middle = (x1 + x2) / 2;
  const points: Point[] = [];
  let length = 0;
  for (let step = 0; step <= STEPS; step++) {
    const t = step / STEPS;
    const a = (1 - t) ** 3;
    const b = 3 * t * (1 - t) ** 2;
    const c = 3 * t ** 2 * (1 - t);
    const d = t ** 3;
    const point: Point = [a * x1 + (b + c) * middle + d * x2, (a + b) * y1 + (c + d) * y2];
    const last = points.at(-1);
    if (last) length += Math.hypot(point[0] - last[0], point[1] - last[1]);
    points.push(point);
  }
  return { path: `M${x1} ${y1}C${middle} ${y1} ${middle} ${y2} ${x2} ${y2}`, length, points };
}

export const FROM_WALLET = RAIL_Y.map((y, rail) => lane(128, 212 + rail * 26, 282, y));
export const TO_BANK = RAIL_Y.map((y, rail) =>
  BANKS.map((_, bank) =>
    lane(384, y + (bank - 2) * 9, 676, bankTop(bank) + (rail === 0 ? 24 : 54)),
  ),
);

/** The point a share of the way along a lane, and to the side of its middle. */
function along({ points }: Lane, share: number, aside: number): Point {
  const at = Math.min(Math.max(share, 0), 1) * STEPS;
  const index = Math.min(Math.floor(at), STEPS - 1);
  const [x, y] = points[index] as Point;
  const [nextX, nextY] = points[index + 1] as Point;
  const dx = nextX - x;
  const dy = nextY - y;
  const size = Math.hypot(dx, dy) || 1;
  const rest = at - index;
  return [x + dx * rest - (dy / size) * aside, y + dy * rest + (dx / size) * aside];
}

const FIRST_LEG = 0.9;
const SECOND_LEG = 1.3;
const LAST_STEP = 0.35;
const SLOW_AFTER = 4;

const FRONT = 14;
const ROW = 11.2;
const ABREAST = 3;
const MAX_ROWS = 24;

export interface Dot {
  id: string;
  x: number;
  y: number;
  kind: "onelink" | "raast" | "slow" | "overdue";
}

/**
 * Where each payment is at a moment, in milliseconds. One without an answer waits at the
 * bank's end of its lane, behind those that were sent before it.
 */
export function placeDots(
  payments: MovingPayment[],
  at: number,
  limitOf: (payment: MovingPayment) => number,
): Dot[] {
  const queued = new Map<string, number>();
  const dots: Dot[] = [];
  for (const payment of payments) {
    const rail = RAILS.indexOf(payment.rail);
    const bank = BANKS.indexOf(payment.bank);
    const first = FROM_WALLET[rail];
    const second = TO_BANK[rail]?.[bank];
    const age = (at - Date.parse(payment.sent_at)) / 1000;
    if (!first || !second || age < 0) continue;

    const answeredFor = payment.answered_at
      ? (at - Date.parse(payment.answered_at)) / 1000
      : -Infinity;
    const arrivedFor = Math.min(answeredFor, age - FIRST_LEG - SECOND_LEG);
    if (arrivedFor >= LAST_STEP) continue;

    const key = `${rail} ${bank}`;
    const place = queued.get(key) ?? 0;
    const row = Math.min(Math.floor(place / ABREAST), MAX_ROWS);
    let point: Point;
    if (arrivedFor >= 0) {
      point = along(second, 1 - (1 - arrivedFor / LAST_STEP) * (FRONT / second.length), 0);
    } else {
      queued.set(key, place + 1);
      if (age < FIRST_LEG) {
        point = along(first, age / FIRST_LEG, ((bank * 5) % 11) - 5);
      } else {
        const stop = 1 - (FRONT + row * ROW) / second.length;
        // They spread out only once they have waited, so normal traffic stays in one line.
        const spread = Math.min(Math.max((age - SLOW_AFTER) * 2, 0), 1);
        const aside = ((place % ABREAST) - 1) * 10.4 * spread;
        point = along(second, Math.min((age - FIRST_LEG) / SECOND_LEG, stop), aside);
      }
    }
    let kind: Dot["kind"] = rail === 0 ? "onelink" : "raast";
    if (arrivedFor < 0 && age > SLOW_AFTER) kind = age > limitOf(payment) ? "overdue" : "slow";
    dots.push({ id: payment.id, x: point[0], y: point[1], kind });
  }
  return dots;
}
