import { Link } from "react-router-dom";

import { useCases } from "../api/queries";
import type { CaseSummary, SlaBand } from "../api/types";
import { useSession } from "../auth/session";
import { Blocks } from "../components/Blocks";
import { Band, Card, PageHeader, Pill, Problem } from "../components/ui";
import { inView, shareUsed } from "../lib/board";
import { dayAndTime, elapsed, words } from "../lib/format";

const DAY_SECONDS = 86_400;

/** How close the open cases are to their SBP deadlines. */
export function Overview() {
  const open = useCases("open");
  const finished = useCases("finished");
  return (
    <main>
      <PageHeader title="Compliance overview">
        Open complaints against their SBP deadlines, measured in working time.
      </PageHeader>
      <Problem error={open.error ?? finished.error} />
      {(open.isLoading || finished.isLoading) && (
        <div className="figures">
          <Blocks count={6} height={131} />
        </div>
      )}
      {open.isLoading && (
        <div className="columns main-and-side">
          <Blocks count={2} height={520} />
        </div>
      )}
      {open.data && finished.data && <Figures cases={open.data} finished={finished.data} />}
      {open.data && (
        <div className="columns main-and-side">
          <Countdown cases={open.data} />
          <ComingDeadlines cases={open.data} />
        </div>
      )}
    </main>
  );
}

function Figures({ cases, finished }: { cases: CaseSummary[]; finished: CaseSummary[] }) {
  const { user } = useSession();
  const inBand = (...bands: SlaBand[]) =>
    cases.filter((item) => bands.includes(item.sla_band)).length;
  const needsSomeone = cases.filter(
    (item) => item.status.startsWith("awaiting_") || item.status === "manual_handling",
  ).length;
  const times = finished.flatMap(({ closed_at, received_at }) =>
    closed_at ? [(Date.parse(closed_at) - Date.parse(received_at)) / 1000] : [],
  );
  const average = times.reduce((sum, seconds) => sum + seconds, 0) / times.length;
  const onTime = finished.filter((item) => item.sla_band !== "breached").length;
  const manual = cases.filter((item) => inView(item, "person", user)).length;
  const lately = `of the last ${finished.length} closed`;
  return (
    <div className="figures">
      <Figure tone="blue" name="Open cases" note={`${needsSomeone} need a person now`}>
        {cases.length}
      </Figure>
      <Figure tone="yellow" name="At risk or critical" note="close to the deadline">
        {inBand("at_risk", "critical")}
      </Figure>
      <Figure tone="red" name="Breached" note="past the deadline">
        {inBand("breached")}
      </Figure>
      <Figure tone="purple" name="Manual review" note="Crow would not decide">
        {manual}
      </Figure>
      <Figure tone="green" name="Average resolution" note={lately}>
        {times.length > 0 ? elapsed(average) : "–"}
      </Figure>
      <Figure tone="teal" name="Closed within SLA" note={lately}>
        {finished.length > 0 ? `${Math.round((onTime / finished.length) * 100)}%` : "–"}
      </Figure>
    </div>
  );
}

function Figure({
  tone,
  name,
  note,
  children,
}: {
  tone: string;
  name: string;
  note: string;
  children: string | number;
}) {
  return (
    <section className="card figure">
      <span className={`dot ${tone}-dot`}>{name}</span>
      <strong>{children}</strong>
      <small>{note}</small>
    </section>
  );
}

function Countdown({ cases }: { cases: CaseSummary[] }) {
  const now = new Date();
  return (
    <Card title="SLA countdown" note="Share of the time to the deadline that has passed">
      {cases.length === 0 && <p className="empty">No case is open.</p>}
      <div className="scroll">
        <table className="countdown">
          <tbody>
            {cases.map((item) => {
              const percent = Math.round(shareUsed(item, now) * 100);
              return (
                <tr key={item.id}>
                  <td>
                    <Link to={`/cases/${item.id}`}>{item.reference}</Link>
                  </td>
                  <td>{item.customer_reference}</td>
                  <td className="meter-cell">
                    <span className={`meter ${item.sla_band}`}>
                      <i style={{ width: `${Math.min(percent, 100)}%` }} />
                    </span>
                  </td>
                  <td className="right">{percent}%</td>
                  <td>
                    <Band item={item} />
                  </td>
                  <td>{words(item.status)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function ComingDeadlines({ cases }: { cases: CaseSummary[] }) {
  const within = (from: number, to: number) =>
    cases.filter(
      ({ remaining_seconds: left }) => left >= from * DAY_SECONDS && left < to * DAY_SECONDS,
    );
  const groups = [
    { name: "Within 1 working day", tone: "red", due: within(0, 1) },
    { name: "Within 2 working days", tone: "yellow", due: within(1, 2) },
    { name: "Within 3 working days", tone: "green", due: within(2, 3) },
  ] as const;
  return (
    <Card title="Coming deadlines">
      <p>Cases whose deadline falls next, and what is still waiting on each.</p>
      {groups.map(({ name, tone, due }) => (
        <div key={name}>
          <p className="muted">{name}</p>
          {due.length === 0 && <p>None</p>}
          {due.slice(0, 4).map((item) => (
            <div className="row" key={item.id}>
              <div>
                <Link to={`/cases/${item.id}`}>{item.reference}</Link>
                <small>{words(item.status)}</small>
              </div>
              <Pill tone={tone}>Due {dayAndTime(item.deadline_at)}</Pill>
            </div>
          ))}
          {due.length > 4 && <p className="muted">and {due.length - 4} more</p>}
        </div>
      ))}
    </Card>
  );
}
