import { Search } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router-dom";

import { useCases } from "../api/queries";
import type { CaseSummary, SlaBand, User } from "../api/types";
import { canDecide, useSession } from "../auth/session";
import { LabelIcon } from "../components/LabelIcon";
import { Card, Problem } from "../components/ui";
import { type Days, daysShown, isDayOff, matches, span } from "../lib/board";
import { BAND_NAMES, dayAndTime, dayNumber, duration, money, words } from "../lib/format";

export function Queue() {
  const { user } = useSession();
  const open = useCases("open");
  const finished = useCases("finished");
  const [typed, setTyped] = useState("");
  const [band, setBand] = useState<SlaBand | "">("");

  const cases = open.data ?? [];
  const shown = cases.filter((item) => matches(item, typed) && (!band || item.sla_band === band));
  const waiting = cases.filter((item) => item.status === waitingStatus(user));

  return (
    <main>
      <section className="card">
        <header className="board-header">
          <div>
            <h1>Deadline board</h1>
            <p className="muted">
              {open.data ? summaryOf(cases) : "Every open case against its SBP deadline."}
            </p>
          </div>
          <label className="search">
            <Search size={15} />
            <input
              type="search"
              placeholder="Case, customer or amount"
              aria-label="Search cases"
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
            />
          </label>
          <select
            aria-label="Urgency"
            value={band}
            onChange={(event) => setBand(event.target.value as SlaBand | "")}
          >
            <option value="">Any urgency</option>
            {Object.entries(BAND_NAMES).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </header>
        <Problem error={open.error} />
        {open.data && (
          <Board
            cases={shown}
            days={daysShown(cases, new Date())}
            isFiltered={shown.length < cases.length}
          />
        )}
        <p className="muted small">
          Deadlines follow the default turnaround times and leave out weekends and public holidays.
        </p>
      </section>

      <div className="columns halves">
        <Card title={canDecide(user) ? "Waiting for your approval" : "Waiting for approval"}>
          {waiting.length === 0 && <p className="muted">Nothing is waiting.</p>}
          {waiting.map((item) => (
            <Row key={item.id} item={item} detail={item.labels.map(words).join(", ")}>
              <Link className="button" to={`/cases/${item.id}/reply`}>
                {canDecide(user) ? "Review" : "Open"}
              </Link>
            </Row>
          ))}
        </Card>
        <Card title="Finished lately">
          <Problem error={finished.error} />
          {finished.data?.length === 0 && <p className="muted">No case has been finished yet.</p>}
          {finished.data?.slice(0, 5).map((item) => (
            <Row
              key={item.id}
              item={item}
              detail={item.closed_at ? `Closed ${dayAndTime(item.closed_at)}` : words(item.status)}
            >
              <Link className="button" to={`/cases/${item.id}`}>
                Open
              </Link>
            </Row>
          ))}
        </Card>
      </div>
    </main>
  );
}

function Row({
  item,
  detail,
  children,
}: {
  item: CaseSummary;
  detail: string;
  children: ReactNode;
}) {
  return (
    <div className="row">
      <div>
        <b>{item.reference}</b>
        <small>
          {detail}, {item.customer_reference}
        </small>
      </div>
      <span className="amount">{item.amount && money(item.amount)}</span>
      {children}
    </div>
  );
}

function Board({
  cases,
  days,
  isFiltered,
}: {
  cases: CaseSummary[];
  days: Days;
  isFiltered: boolean;
}) {
  const { user } = useSession();
  const now = new Date();
  const today = dayNumber(now);
  const numbers = Array.from({ length: days.count }, (_, index) => days.first + index);

  if (cases.length === 0) {
    return (
      <p className="empty">{isFiltered ? "No open case matches." : "There are no open cases."}</p>
    );
  }
  return (
    <div>
      <div className="board board-days">
        <small>Case</small>
        <small className="board-amount">Amount</small>
        <div className="days">
          {numbers.map((day) => (
            <Day key={day} day={day} isToday={day === today} />
          ))}
        </div>
        <small className="board-step">Next step</small>
      </div>
      {cases.map((item) => {
        const isWaiting = item.status === waitingStatus(user);
        return (
          <Link
            key={item.id}
            to={isWaiting ? `/cases/${item.id}/reply` : `/cases/${item.id}`}
            className="board"
          >
            <span className="board-case">
              <b>{item.reference}</b>
              <small>
                {item.customer_reference}
                {item.rail && `, ${words(item.rail)}`}
              </small>
            </span>
            <b className="board-amount">{item.amount && money(item.amount)}</b>
            <span className="track">
              {numbers.map(
                (day, index) =>
                  isDayOff(day) && (
                    <span
                      key={day}
                      className="day-off"
                      style={{
                        left: `${(index / days.count) * 100}%`,
                        width: `${100 / days.count}%`,
                      }}
                    />
                  ),
              )}
              <CaseBar item={item} days={days} now={now} />
            </span>
            {isWaiting && canDecide(user) ? (
              <span className="board-step review">Review</span>
            ) : (
              <span className="board-step">
                {item.status === "manual_handling" ? "Needs a person" : words(item.status)}
              </span>
            )}
          </Link>
        );
      })}
    </div>
  );
}

function CaseBar({ item, days, now }: { item: CaseSummary; days: Days; now: Date }) {
  const { from, to, passed } = span(item, days, now);
  const label = item.labels[0];
  const name = label
    ? words(label)
    : item.status === "manual_handling"
      ? "Cause not clear"
      : words(item.status);
  // The time goes where there is room: after the bar, before it, or on a bar that fills the row.
  const side = to <= 74 ? "after" : from >= 26 ? "before" : "inside";
  return (
    <span
      className={`case-bar ${item.sla_band}`}
      style={{ left: `${from}%`, width: `${to - from}%` }}
      title={BAND_NAMES[item.sla_band]}
    >
      <span className="case-bar-fill">
        <i style={{ width: `${passed}%` }} />
        <span className="bar-icon">
          <LabelIcon label={label} />
        </span>
        <b>{name}</b>
      </span>
      <span className={`case-time ${side}`}>
        <span className="case-time-name">{name}, </span>
        {duration(item.remaining_seconds)} {item.sla_band === "breached" ? "late" : "left"}
      </span>
    </span>
  );
}

function Day({ day, isToday }: { day: number; isToday: boolean }) {
  const date = new Date(day * 86_400_000);
  const name = date.toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" });
  return (
    <span className={`day ${isToday ? "today" : ""} ${isDayOff(day) ? "off" : ""}`}>
      <small>{name}</small>
      <b>{date.getUTCDate()}</b>
    </span>
  );
}

/** The status of a case that waits for this person's approval. */
const waitingStatus = (user: User) =>
  user.role === "senior_approver" ? "awaiting_senior_approval" : "awaiting_approval";

function summaryOf(cases: CaseSummary[]): string {
  const late = cases.filter((item) => item.sla_band === "breached").length;
  const open = `${cases.length} open ${cases.length === 1 ? "case" : "cases"}`;
  const lateness = late === 0 ? "Nothing is late" : `${late} ${late === 1 ? "is" : "are"} late`;
  return `${open}, the most urgent first. ${lateness}.`;
}
