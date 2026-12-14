import { useEffect, useRef } from "react";

import type { ControlRoom, RouteStatus } from "../../api/types";
import { words } from "../../lib/format";
import { shortMoney, usualAnswer } from "../../lib/incident";
import {
  BANKS,
  type Dot,
  FROM_WALLET,
  RAILS,
  RAIL_Y,
  TO_BANK,
  bankTop,
  placeDots,
} from "../../lib/routeMap";

const COLOURS: Record<Dot["kind"], string> = {
  onelink: "#2f6df2",
  raast: "#8250ec",
  slow: "#ffb400",
  overdue: "#e5262e",
};
const BANK_COLOURS = ["#e8503f", "#3a6fe6", "#1f9f5c", "#7443dd", "#23849a"];
const BANK_MARKS = ["HBL", "UBL", "MCB", "MZ", "AF"];
const ANSWERS_SHOWN = 16;
const BACK_SHOWN_MS = 60_000;

// The picture runs this far behind, so that the next news arrives before it is needed.
const BEHIND_MS = 1_900;
const MOST_DOTS = 180;
const SVG = "http://www.w3.org/2000/svg";

/** The payments on their way, from the wallet through 1LINK and Raast to the banks. */
export function RouteMap({ room }: { room: ControlRoom }) {
  const { incident } = room;
  const routeTo = (rail: number, bank: number) =>
    room.routes.find((route) => route.rail === RAILS[rail] && route.bank === BANKS[bank]);
  const lanes = TO_BANK.flatMap((ofRail, rail) =>
    ofRail.map(({ path }, bank) => ({ path, rail, isSilent: !!routeTo(rail, bank)?.is_silent })),
  );
  // A broken lane is wide, so it is drawn over the others.
  lanes.sort((a, b) => Number(a.isSilent) - Number(b.isSilent));

  return (
    <svg
      className="route-map"
      viewBox="-8 -6 916 452"
      role="img"
      aria-label={`${room.per_minute} payments a minute, from Kestrel through 1LINK and Raast to five banks`}
    >
      {FROM_WALLET.map(({ path }, rail) => (
        <path key={path} d={path} className={`lane wide rail-${rail}`} />
      ))}
      {lanes.map(({ path, rail, isSilent }) => (
        <path key={path} d={path} className={`lane rail-${rail}${isSilent ? " silent" : ""}`} />
      ))}
      <Dots room={room} />
      <g className="place">
        <rect x={6} y={168} width={126} height={114} rx={20} />
        <text x={69} y={218} className="name" textAnchor="middle">
          Kestrel
        </text>
        <text x={69} y={239} textAnchor="middle">
          wallet
        </text>
        <text x={69} y={264} textAnchor="middle">
          {room.per_minute} a minute
        </text>
      </g>
      {RAIL_Y.map((y, rail) => (
        <g key={y} className={`place rail-${rail}`}>
          <rect x={278} y={y - 34} width={108} height={68} rx={20} />
          <text x={332} y={y - 1} className="name" textAnchor="middle">
            {words(RAILS[rail] ?? "")}
          </text>
          <text x={332} y={y + 18} textAnchor="middle">
            {rail === 0 ? "switch" : "instant"}
          </text>
        </g>
      ))}
      {BANKS.map((bank, index) => (
        <Bank
          key={bank}
          index={index}
          routes={[routeTo(0, index), routeTo(1, index)]}
          isBack={
            !!incident?.answering_since &&
            incident.banks.includes(bank) &&
            Date.parse(room.now) - Date.parse(incident.answering_since) < BACK_SHOWN_MS
          }
        />
      ))}
      {incident && !incident.recovered_at && incident.waiting > 0 && (
        <g className="tag">
          <rect x={358} y={2} width={212} height={34} rx={17} />
          <text x={464} y={24} textAnchor="middle">
            {incident.waiting} waiting, {shortMoney(incident.waiting_amount)}
          </text>
        </g>
      )}
    </svg>
  );
}

function Bank({
  index,
  routes,
  isBack,
}: {
  index: number;
  routes: (RouteStatus | undefined)[];
  isBack: boolean;
}) {
  const top = bankTop(index);
  const silent = routes.filter((route) => route?.is_silent);
  const usual = usualAnswer(routes);
  let tone = "";
  let detail = usual ? `Answers in ${usual} s` : "No payments yet";
  if (silent.length > 0) {
    tone = "bad";
    detail = silent.length === 2 ? "No answer" : `No answer on ${words(silent[0]?.rail ?? "")}`;
  } else if (isBack) {
    tone = "good";
    detail = "Answering again";
  }
  return (
    <g className={`place bank ${tone}`}>
      <rect x={674} y={top} width={220} height={76} rx={20} />
      <circle cx={708} cy={top + 38} r={19} fill={BANK_COLOURS[index]} />
      <text x={708} y={top + 42.5} className="mark" textAnchor="middle">
        {BANK_MARKS[index]}
      </text>
      <text x={738} y={top + 22} className="name">
        {words(BANKS[index] ?? "")}
      </text>
      <text x={738} y={top + 40} className="detail">
        {detail}
      </text>
      {/* The latest payments, one row for each rail. */}
      {routes.map((route, rail) =>
        Array.from({ length: ANSWERS_SHOWN }, (_, place) => {
          const answers = route?.last_answers ?? [];
          const isAnswered = answers[answers.length - ANSWERS_SHOWN + place];
          return (
            <rect
              key={`${rail} ${place}`}
              className={`answer ${isAnswered === undefined ? "" : isAnswered ? "yes" : "no"}`}
              x={738 + place * 8.8}
              y={top + 49 + rail * 10}
              width={6.4}
              height={7}
              rx={2}
            />
          );
        }),
      )}
    </g>
  );
}

/** Moved by hand, because React should not redraw the page for every frame. */
function Dots({ room }: { room: ControlRoom }) {
  const group = useRef<SVGGElement>(null);
  const latest = useRef(room);
  const clockAhead = useRef<number | null>(null);

  useEffect(() => {
    latest.current = room;
    // How far the server's clock is ahead of this page's. Small differences come from the
    // network, and following them at once would make the payments stutter.
    const measured = Date.parse(room.now) - performance.now();
    const known = clockAhead.current;
    const isFarOff = known === null || Math.abs(measured - known) > 3_000;
    clockAhead.current = isFarOff ? measured : known + (measured - known) / 8;
  }, [room]);

  useEffect(() => {
    const parent = group.current;
    if (!parent) return;
    const circles = Array.from({ length: MOST_DOTS }, () => {
      const circle = document.createElementNS(SVG, "circle");
      circle.setAttribute("r", "4.6");
      parent.append(circle);
      return circle;
    });
    function draw() {
      const { moving, routes, now } = latest.current;
      // Without news the picture stands still: a payment is not late because the line is down.
      const at = Math.min(
        performance.now() + (clockAhead.current ?? 0) - BEHIND_MS,
        Date.parse(now),
      );
      const limits = new Map(routes.map((one) => [`${one.rail} ${one.bank}`, one.limit_seconds]));
      const dots = placeDots(
        moving,
        at,
        ({ rail, bank }) => limits.get(`${rail} ${bank}`) ?? Infinity,
      );
      circles.forEach((circle, index) => {
        const dot = dots[index];
        circle.style.display = dot ? "" : "none";
        if (!dot) return;
        circle.setAttribute("cx", dot.x.toFixed(1));
        circle.setAttribute("cy", dot.y.toFixed(1));
        circle.setAttribute("fill", COLOURS[dot.kind]);
      });
    }
    let frame = 0;
    let timer = 0;
    function drawEveryFrame() {
      draw();
      frame = requestAnimationFrame(drawEveryFrame);
    }
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      timer = window.setInterval(draw, 1_000);
    } else {
      drawEveryFrame();
    }
    return () => {
      cancelAnimationFrame(frame);
      window.clearInterval(timer);
      circles.forEach((circle) => circle.remove());
    };
  }, []);

  return <g ref={group} className="dots" />;
}
