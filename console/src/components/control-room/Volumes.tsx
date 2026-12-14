import type { ControlRoom } from "../../api/types";
import { clock } from "../../lib/format";

// The share of the width that the name of a mark needs.
const ROOM = 0.13;

/** How many payments were sent in each short period, and how they went. */
export function Volumes({ room }: { room: ControlRoom }) {
  const { volumes, incident } = room;
  const from = Date.parse(volumes[0]?.starts_at ?? room.now);
  const period = Date.parse(volumes[1]?.starts_at ?? room.now) - from;
  const span = period * volumes.length;
  const highest = Math.max(8, ...volumes.map((one) => one.answered + one.waiting + one.late));
  const height = (value: number) => ({ height: `${(value / highest) * 100}%` });

  const events = incident && [
    { name: "Crow noticed", at: incident.noticed_at },
    { name: "First complaint", at: incident.first_complaint_at },
    { name: "Answers again", at: incident.answering_since },
  ];
  const marks = (events ?? []).flatMap(({ name, at }) => {
    const share = at ? (Date.parse(at) - from) / span : -1;
    return share >= 0 && share <= 1 ? [{ name, share }] : [];
  });
  const minutes = volumes.flatMap(({ starts_at }, index) =>
    Date.parse(starts_at) % 60_000 === 0 && index < volumes.length - 2
      ? [{ starts_at, share: index / volumes.length }]
      : [],
  );

  return (
    <section className="card volumes">
      <header className="card-header">
        <h2>Payments in the last {Math.round(span / 60_000)} minutes</h2>
        <div className="legend">
          <span className="dot answered-dot">Answered</span>
          <span className="dot waiting-dot">Waiting</span>
          <span className="dot late-dot">Answered late</span>
        </div>
      </header>
      <div className="volume-plot" role="img" aria-label="Payments sent every ten seconds">
        {volumes.map(({ starts_at, answered, waiting, late }) => (
          <div
            key={starts_at}
            className="volume"
            title={`${clock(starts_at)}: ${answered} answered, ${waiting} waiting, ${late} answered late`}
          >
            {waiting > 0 && <i className="waiting" style={height(waiting)} />}
            {late > 0 && <i className="late" style={height(late)} />}
            {answered > 0 && <i className="answered" style={height(answered)} />}
          </div>
        ))}
        {marks.map(({ name, share }, index) => (
          <span
            key={name}
            className={index === 0 && share > ROOM ? "mark before" : "mark"}
            style={{ left: `${share * 100}%` }}
            title={name}
          >
            {(index === 0 || (marks[index + 1]?.share ?? 1) - share > ROOM) && name}
          </span>
        ))}
      </div>
      <div className="volume-times" aria-hidden="true">
        {minutes.map(({ starts_at, share }) => (
          <span key={starts_at} style={{ left: `${share * 100}%` }}>
            {clock(starts_at).slice(0, 5)}
          </span>
        ))}
      </div>
    </section>
  );
}
