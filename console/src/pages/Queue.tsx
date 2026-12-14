import { ArrowUpRight, Calendar, FileCheck, Funnel, Search } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";

import { useCases } from "../api/queries";
import type { CaseSummary, SlaBand } from "../api/types";
import { canDecide, useSession } from "../auth/session";
import { Blocks } from "../components/Blocks";
import { CaseTable } from "../components/CaseTable";
import { LabelIcon } from "../components/LabelIcon";
import { Segments } from "../components/Segments";
import { Card, CustomerAvatar, Problem } from "../components/ui";
import {
  type Days,
  type View,
  daysShown,
  inView,
  isDayOff,
  matches,
  placeOf,
  span,
  viewOf,
} from "../lib/board";
import { BAND_NAMES, dayAndTime, dayNumber, longDate, money, timeLeft, words } from "../lib/format";

const ON_BOARD = 6;
const FEWEST_DAYS = 14;

const VIEW_NAMES: Record<View, string> = {
  all: "All open cases",
  waiting: "Waiting for approval",
  person: "Needs a person",
  stuck: "Stuck payments",
  soon: "Due within 3 working days",
  large: "PKR 20,000 or more",
};

interface Wanted {
  show?: View;
  find?: string;
}

export function Queue() {
  const { user } = useSession();
  const open = useCases("open");
  const [params, setParams] = useSearchParams();
  const { hash, key } = useLocation();
  const [band, setBand] = useState<SlaBand | "">("");
  const view = viewOf(params);
  const typed = params.get("find") ?? "";
  const isLoaded = open.data !== undefined;

  // Links to the list at the bottom, such as the search field's, end in #cases.
  useEffect(() => {
    if (isLoaded && hash === "#cases") {
      document.getElementById("cases")?.scrollIntoView({ block: "start" });
    }
  }, [isLoaded, hash, key]);

  const cases = open.data ?? [];
  const urgent = cases.filter((item) => !band || item.sla_band === band).slice(0, ON_BOARD);
  const listed = cases.filter((item) => inView(item, view, user) && matches(item, typed));
  const count = (name: View) =>
    isLoaded ? cases.filter((item) => inView(item, name, user)).length : undefined;

  function look({ show = "all", find = "" }: Wanted) {
    const next = new URLSearchParams();
    if (show !== "all") next.set("show", show);
    if (find) next.set("find", find);
    setParams(next, { preventScrollReset: true });
  }

  return (
    <main>
      <section className="card">
        <header className="board-header">
          <h1>Deadline board</h1>
          <span className="chip">
            <Calendar size={15} /> {longDate(new Date())}
          </span>
          <label className="chip">
            <Funnel size={15} />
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
          </label>
          <Link className="chip" to="/#cases">
            <ArrowUpRight size={15} /> All cases
          </Link>
        </header>
        <Problem error={open.error} />
        {open.isLoading && (
          <div className="board">
            <Blocks height={49} />
            <Blocks count={ON_BOARD} height={58} />
          </div>
        )}
        {isLoaded && <Board cases={urgent} isFiltered={band !== ""} />}
      </section>

      <div className="columns queue-cards">
        <DueNext cases={open.data} />
        <Waiting cases={open.data?.filter((item) => inView(item, "waiting", user))} />
        <LookUp onLook={look} />
      </div>

      <section className="card" id="cases">
        <header className="card-header">
          <h2>{typed ? `Cases matching “${typed}”` : VIEW_NAMES[view]}</h2>
          <span className="card-note">Most urgent first</span>
          <Segments
            label="Cases shown"
            value={typed ? null : view}
            onChange={(show) => look({ show })}
            options={[
              {
                value: "waiting",
                name: canDecide(user) ? "Waiting for you" : "Waiting",
                count: count("waiting"),
              },
              { value: "person", name: "Needs a person", count: count("person") },
              { value: "all", name: "All open", count: open.data?.length },
            ]}
          />
        </header>
        {open.isLoading && <Blocks count={8} height={38} />}
        {isLoaded && listed.length === 0 && <p className="empty">No open case matches.</p>}
        {listed.length > 0 && <CaseTable cases={listed} />}
      </section>
    </main>
  );
}

function DueNext({ cases }: { cases: CaseSummary[] | undefined }) {
  return (
    <Card
      title="Due next"
      aside={
        <Link className="chip" to="/?show=soon#cases">
          <ArrowUpRight size={15} /> View all
        </Link>
      }
    >
      {!cases && <Blocks count={2} height={122} />}
      {cases?.length === 0 && <p className="muted">No case is open.</p>}
      {cases?.slice(0, 2).map((item) => (
        <Link key={item.id} to={`/cases/${item.id}`} className={`due ${item.sla_band}`}>
          <span className="due-top">
            <strong>
              {item.reference} · {titleOf(item)}
            </strong>
            <span className="time-chip">{timeLeft(item)}</span>
          </span>
          <span>
            {item.amount && `${money(item.amount)}, `}
            {item.customer_reference}, {words(item.channel)}
          </span>
          <span className="due-facts">
            <span>Due {dayAndTime(item.deadline_at)}</span>
            <span>{words(item.sla_category)}</span>
          </span>
        </Link>
      ))}
    </Card>
  );
}

function Waiting({ cases }: { cases: CaseSummary[] | undefined }) {
  const { user } = useSession();
  return (
    <Card
      title={canDecide(user) ? "Waiting for you" : "Waiting for approval"}
      aside={
        <Link className="chip" to="/?show=waiting#cases">
          <ArrowUpRight size={15} /> View all
        </Link>
      }
    >
      {cases?.length === 0 && <p className="muted">Nothing is waiting.</p>}
      <div className="people">
        {!cases && <Blocks count={4} height={162} />}
        {cases?.slice(0, 4).map((item) => (
          <Link key={item.id} to={`/cases/${item.id}/reply`}>
            <CustomerAvatar reference={item.customer_reference} />
            <b>{item.reference}</b>
            <small>{titleOf(item)}</small>
            <span className="draft-chip">
              <FileCheck size={14} /> {canDecide(user) ? "Review reply" : "Open reply"}
            </span>
          </Link>
        ))}
      </div>
    </Card>
  );
}

/** Filters the list below. It does not ask the AI anything. */
function LookUp({ onLook }: { onLook: (wanted: Wanted) => void }) {
  const { user } = useSession();
  const [typed, setTyped] = useState("");

  function go(wanted: Wanted) {
    onLook(wanted);
    document.getElementById("cases")?.scrollIntoView({ block: "start" });
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    go({ find: typed.trim() });
  }

  return (
    <section className="card look-up">
      <span className="orb" aria-hidden="true" />
      <h2>
        {greeting(new Date())}, {user.name.split(" ")[0]}.<br />
        What can I look up for you?
      </h2>
      <div className="suggested">
        {(["stuck", "soon", "large", "person"] as const).map((show) => (
          <button key={show} className="chip" onClick={() => go({ show })}>
            {VIEW_NAMES[show]}
          </button>
        ))}
      </div>
      <form onSubmit={submit}>
        <Search size={16} />
        <input
          aria-label="Case number, customer or amount"
          placeholder="Case number, customer or amount"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
        <button className="button primary" disabled={!typed.trim()}>
          Find
        </button>
      </form>
    </section>
  );
}

function Board({ cases, isFiltered }: { cases: CaseSummary[]; isFiltered: boolean }) {
  const now = new Date();
  const today = dayNumber(now);
  if (cases.length === 0) {
    return (
      <p className="empty">{isFiltered ? "No open case matches." : "No case is open right now."}</p>
    );
  }
  const days = daysShown(cases, now, FEWEST_DAYS);
  const numbers = Array.from({ length: days.count }, (_, index) => days.first + index);
  return (
    <div className="board">
      <div className="board-row board-days">
        <span className="muted">Most urgent cases</span>
        <div className="days">
          {numbers.map((day) => (
            <Day key={day} day={day} isToday={day === today} />
          ))}
        </div>
      </div>
      {cases.map((item) => (
        <Link key={item.id} to={`/cases/${item.id}`} className="board-row">
          <span className="board-case">
            <CustomerAvatar reference={item.customer_reference} />
            <span>
              <b>{item.reference}</b>
              <small>
                {item.rail && `${words(item.rail)}, `}
                {item.customer_reference}
              </small>
            </span>
          </span>
          <span className="track">
            <span className="days">
              {numbers.map((day) => (
                <i key={day} className={isDayOff(day) ? "off" : ""} />
              ))}
            </span>
            <CaseBar item={item} days={days} now={now} />
            <span className="now-line" style={{ left: `${placeOf(now, days)}%` }} />
          </span>
        </Link>
      ))}
    </div>
  );
}

function CaseBar({ item, days, now }: { item: CaseSummary; days: Days; now: Date }) {
  const { from, to } = span(item, days, now);
  return (
    <span
      className={`case-bar ${item.sla_band}`}
      style={{ left: `${from}%`, width: `${to - from}%` }}
    >
      <span className="case-bar-fill">
        <span className="bar-icon">
          <LabelIcon label={item.labels[0]} />
        </span>
        <span className="case-bar-name">
          {titleOf(item)}
          {item.amount && <span> · {money(item.amount)}</span>}
        </span>
      </span>
      {/* On a short bar it stands beside the bar, on the side that has room. */}
      <span className={`time-chip ${to <= 80 ? "after" : "before"}`}>
        <span>{BAND_NAMES[item.sla_band]} · </span>
        {timeLeft(item)}
      </span>
    </span>
  );
}

function Day({ day, isToday }: { day: number; isToday: boolean }) {
  const date = new Date(day * 86_400_000);
  const name = date.toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" });
  return (
    <span className={`day ${isToday ? "today" : ""} ${isDayOff(day) ? "off" : ""}`}>
      {name} <span>{date.getUTCDate()}</span>
    </span>
  );
}

function titleOf(item: CaseSummary): string {
  const label = item.labels[0];
  if (label) return words(label);
  return item.status === "manual_handling" ? "Cause not clear" : words(item.status);
}

function greeting(now: Date): string {
  const hour = (now.getUTCHours() + 5) % 24;
  if (hour < 12) return "Good morning";
  return hour < 17 ? "Good afternoon" : "Good evening";
}
