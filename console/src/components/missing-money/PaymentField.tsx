import { useEffect, useMemo, useRef, useState } from "react";

import type { Check, FileDifference } from "../../api/types";
import {
  type Point,
  SWEEP_MS,
  cellOf,
  grouped,
  isOff,
  layOut,
  spread,
} from "../../lib/missingMoney";

const USUAL_ASPECT = 5;
const SIZE = 0.62;
// More than this many marks would cover each other.
const MOST_NUMBERS = 40;

/** Every payment of the day as a square. The ones that agree fade, and the others stay. */
export function PaymentField({
  check,
  differences,
  active,
  isFresh,
  onPoint,
}: {
  check: Check;
  differences: FileDifference[];
  active: string | null;
  /** Show how the two sides are compared, because it has just happened. */
  isFresh: boolean;
  onPoint: (id: string | null) => void;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const aspect = useAspect(frame);
  const grid = useMemo(() => layOut(check.payments, aspect), [check.payments, aspect]);
  const off = useMemo(
    () => new Set(check.differences.map(({ position }) => position)),
    [check.differences],
  );
  // One path for all of them, because thousands of shapes would be slow to draw.
  const agreed = useMemo(() => {
    const inset = (1 - SIZE) / 2;
    let path = "";
    for (let position = 0; position < check.payments; position++) {
      if (off.has(position)) continue;
      const { x, y } = cellOf(position, grid);
      path += `M${x + inset} ${y + inset}h${SIZE}v${SIZE}h-${SIZE}z`;
    }
    return path;
  }, [check.payments, grid, off]);
  const { radius } = grid;
  const hasNumbers = differences.length <= MOST_NUMBERS;
  const marks = useMemo(() => {
    const cells = differences.map(({ position }) => cellOf(position, grid));
    return hasNumbers ? spread(cells, grid) : cells;
  }, [differences, grid, hasNumbers]);

  return (
    <div ref={frame} className={isFresh ? "payment-field fresh" : "payment-field"}>
      <svg
        viewBox={`${-radius} ${-radius} ${grid.columns + 2 * radius} ${grid.rows + 2 * radius}`}
        role="img"
        aria-label={`${grouped(check.agreed)} of ${grouped(check.payments)} payments agree`}
      >
        <path className="unchecked" d={agreed} />
        <path className="agreed" d={agreed} />
        {isFresh && (
          <rect
            className="sweep"
            y={-radius}
            width={0.35}
            height={grid.rows + 2 * radius}
            style={{ "--end": `${grid.columns}px` } as React.CSSProperties}
          />
        )}
        {differences.map((difference, index) => {
          const { x, y } = marks[index] as Point;
          return (
            <g
              key={difference.id}
              className={`mark ${isOff(difference) ? "" : "good"} ${active === difference.id ? "active" : ""}`}
              style={{ animationDelay: `${(SWEEP_MS * x) / grid.columns}ms` }}
              onMouseEnter={() => onPoint(difference.id)}
              onMouseLeave={() => onPoint(null)}
            >
              <circle cx={x + 0.5} cy={y + 0.5} r={radius} />
              {hasNumbers && (
                <text x={x + 0.5} y={y + 0.5} fontSize={radius * 1.1} dominantBaseline="central">
                  {index + 1}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/** How wide an element is for its height, so that the squares fill it. */
function useAspect(element: React.RefObject<HTMLElement | null>): number {
  const [aspect, setAspect] = useState(USUAL_ASPECT);
  useEffect(() => {
    if (!element.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      const { width = 0, height = 0 } = entry?.contentRect ?? {};
      if (width > 0 && height > 0) setAspect(width / height);
    });
    observer.observe(element.current);
    return () => observer.disconnect();
  }, [element]);
  return aspect;
}
