import { Search } from "lucide-react";
import { type CSSProperties, type ReactNode, useState } from "react";
import { Link } from "react-router-dom";

import { useCases } from "../api/queries";
import type { CaseSummary, SlaBand } from "../api/types";
import { canDecide, useSession } from "../auth/session";
import { LabelIcon } from "../components/LabelIcon";
import { Card, Pill, Problem } from "../components/ui";
import { DAYS_SHOWN, firstDay, matches, span } from "../lib/board";
import { BAND_NAMES, dayAndTime, dayNumber, duration, money, words } from "../lib/format";

export function Queue() {
  const { user } = useSession();
  const open = useCases("open");
  const finished = useCases("finished");
  const [typed, setTyped] = useState("");
  const [band, setBand] = useState<SlaBand | "">("");

  const cases = open.data ?? [];
  const shown = cases.filter((item) => matches(item, typed) && (!band || item.sla_band === band));
  const waiting = cases.filter(
    (item) =>
      item.status ===
      (user.role === "senior_approver" ? "awaiting_senior_approval" : "awaiting_approval"),
  );

  return (
    <main>
      <section className="card">
        <header className="board-header">
          <div>
            <h1>Deadline board</h1>
            <p className="muted">
              Every open case against its SBP deadline. The most urgent sit at the top.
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
        {open.data && <Board cases={shown} isFiltered={shown.length < cases.length} />}
        <p className="muted small">
          Deadlines follow the default turnaround times and leave out weekends. Public holidays are
          not counted yet.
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

function Board({ cases, isFiltered }: { cases: CaseSummary[]; isFiltered: boolean }) {
  const now = new Date();
  const first = firstDay(cases, now);
  const today = dayNumber(now);
  const days = Array.from({ length: DAYS_SHOWN }, (_, index) => first + index);

  if (cases.length === 0) {
    return (
      <p className="empty">{isFiltered ? "No open case matches." : "There are no open cases."}</p>
    );
  }
  return (
    <div className="board-scroll">
      <div className="board" style={{ "--days": DAYS_SHOWN } as CSSProperties}>
        <span className="muted small">Most urgent first</span>
        {days.map((day) => (
          <Day key={day} day={day} isToday={day === today} />
        ))}
      </div>
      {cases.map((item) => {
        const { from, to } = span(item, first, now);
        const label = item.labels[0];
        return (
          <Link
            key={item.id}
            to={`/cases/${item.id}`}
            className="board"
            style={{ "--days": DAYS_SHOWN } as CSSProperties}
          >
            <span className="board-case">
              <b>{item.reference}</b>
              <small>
                {item.customer_reference}
                {item.rail && ` on ${words(item.rail)}`}
              </small>
            </span>
            {days.map((day, index) => (
              <span
                key={day}
                className={isWeekend(day) ? "cell weekend" : "cell"}
                style={{ gridColumn: index + 2 }}
              />
            ))}
            <span
              className={`bar ${item.sla_band}`}
              style={{ gridColumn: `${from + 1} / ${to + 2}` }}
            >
              <span className="bar-icon">
                <LabelIcon label={label} />
              </span>
              <b>{label ? words(label) : words(item.status)}</b>
              {item.amount && <span>{money(item.amount)}</span>}
              <span className="spacer" />
              <span className="bar-time">
                {BAND_NAMES[item.sla_band]}, {duration(item.remaining_seconds)}
                {item.sla_band === "breached" && " ago"}
              </span>
            </span>
            <span className="board-status">
              <Pill>{words(item.status)}</Pill>
            </span>
          </Link>
        );
      })}
    </div>
  );
}

function Day({ day, isToday }: { day: number; isToday: boolean }) {
  const date = new Date(day * 86_400_000);
  const name = date.toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" });
  return (
    <span className={`day ${isToday ? "today" : ""} ${isWeekend(day) ? "weekend" : ""}`}>
      <small>{name}</small>
      <b>{date.getUTCDate()}</b>
    </span>
  );
}

function isWeekend(day: number): boolean {
  return [0, 6].includes(new Date(day * 86_400_000).getUTCDay());
}
