import { ArrowLeftRight, FileText, Landmark, Lock, TriangleAlert, Wallet } from "lucide-react";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

import type { CaseDetail, PaymentTimeline, TimelineStep } from "../api/types";
import { Dialog } from "../components/Dialog";
import { Card, Pill } from "../components/ui";
import { clock, dayAndTime, thousandths, words } from "../lib/format";
import { eventDetail, eventTitle, routeOf } from "../lib/story";

type Source = "wallet" | "switch" | "problem" | "good" | "customer";

interface Entry {
  key: string;
  at: string;
  source: Source;
  title: string;
  from: string;
  detail: string;
  step?: TimelineStep;
}

export function Timeline({
  detail,
  timeline,
}: {
  detail: CaseDetail;
  timeline: PaymentTimeline | undefined;
}) {
  // The investigation tab links to single events.
  const chosen = useLocation().hash.slice(1);
  const [opened, setOpened] = useState<TimelineStep | null>(null);
  useEffect(() => {
    if (chosen) document.getElementById(chosen)?.scrollIntoView({ block: "center" });
  }, [chosen]);

  const steps = timeline?.steps ?? [];
  const entries: Entry[] = [
    ...steps.map((step) => ({
      key: step.event.id,
      at: step.event.occurred_at,
      source: sourceOf(step),
      title: eventTitle(step.event),
      from: words(step.event.source_system),
      detail: eventDetail(step.event),
      step,
    })),
    ...detail.complaints.map((complaint) => ({
      key: complaint.id,
      at: complaint.received_at,
      source: "customer" as const,
      title: "Complaint received",
      from: words(complaint.channel),
      detail: "The customer reported the problem",
    })),
  ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));

  return (
    <div className="columns main-and-side">
      <Card
        title="Payment timeline"
        note={`${steps.length} records, ordered by their own time`}
        aside={
          <span className="legend">
            <span className="dot ink-dot">Wallet</span>
            <span className="dot blue-dot">Switch</span>
            <span className="dot red-dot">Problem</span>
          </span>
        }
      >
        {timeline && <RouteStrip timeline={timeline} />}
        <ol className="timeline">
          {entries.map(({ key, at, source, title, from, detail: text, step }) => (
            <li key={key} id={key} className={`${source} ${key === chosen ? "chosen" : ""}`}>
              <time dateTime={at} title={dayAndTime(at)}>
                {clock(at)}
                <small>{thousandths(at)}</small>
              </time>
              <div>
                <p>
                  <b>{title}</b> <span className="muted">{from}</span>
                </p>
                <p>
                  {text}
                  {step && <span className="muted">State: {words(step.state)}</span>}
                </p>
                {step?.event.correlation_score && (
                  <p className="signals">
                    <span className="muted">Correlation {step.event.correlation_score}</span>
                    {step.event.correlation_signals.map((signal) => (
                      <span key={signal}>✓ {words(signal)}</span>
                    ))}
                  </p>
                )}
                {step?.is_anomaly && (
                  <p className="anomaly">
                    This outcome was not possible at that point, so it was not applied.
                  </p>
                )}
              </div>
              {step && (
                <button className="chip" onClick={() => setOpened(step)}>
                  <FileText size={14} /> Record
                </button>
              )}
            </li>
          ))}
        </ol>
      </Card>
      <div className="stack">
        {timeline && <PaymentState timeline={timeline} />}
        <Complaint detail={detail} />
      </div>
      {opened && <Record event={opened.event} onClose={() => setOpened(null)} />}
    </div>
  );
}

function sourceOf({ event, is_anomaly }: TimelineStep): Source {
  if (is_anomaly || ["failed", "timed_out"].includes(event.event_type)) return "problem";
  if (event.event_type === "credited") return "good";
  return event.event_type === "forwarded" ? "switch" : "wallet";
}

function RouteStrip({ timeline }: { timeline: PaymentTimeline }) {
  const { payment } = timeline;
  const route = routeOf(timeline);
  return (
    <div className="route">
      <div className="stop">
        <span className="tile wallet">
          <Wallet size={18} />
        </span>
        <div>
          <b>{words(payment.sender_institution)}</b>
          <small>{route.debitedAt ? `Debited at ${route.debitedAt}` : "No debit reported"}</small>
        </div>
      </div>
      {route.hasSwitch && (
        <>
          <span className={route.forwardedAt ? "leg" : "leg broken"} />
          <div className="stop">
            <span className="tile switch">
              <ArrowLeftRight size={18} />
            </span>
            <div>
              <b>{words(payment.rail)}</b>
              <small>
                {route.forwardedAt ? `Forwarded at ${route.forwardedAt}` : "Not forwarded"}
              </small>
            </div>
          </div>
        </>
      )}
      <span className={route.isDelivered ? "leg" : "leg broken"} />
      <div className="stop">
        <span className={route.isDelivered ? "tile arrived" : "tile missing"}>
          <Landmark size={18} />
        </span>
        <div>
          <b>
            {payment.beneficiary_institution
              ? words(payment.beneficiary_institution)
              : "Receiving bank"}
          </b>
          <small>{route.outcome}</small>
        </div>
      </div>
    </div>
  );
}

const OUTCOMES = ["credited", "failed", "reversed"] as const;

function PaymentState({ timeline: { payment } }: { timeline: PaymentTimeline }) {
  const flags = [
    payment.is_stuck && { name: "Stuck.", text: "No outcome within the time allowed (BR-14)." },
    payment.is_duplicate && {
      name: "Possible duplicate.",
      text: "A matching debit is close in time (BR-15).",
    },
    payment.has_amount_mismatch && {
      name: "Mismatch.",
      text: "Amounts differ between the records.",
    },
    payment.has_anomaly && {
      name: "Out of order.",
      text: "A record reported an outcome that was not possible.",
    },
  ].filter((flag) => flag !== false);
  const state = (name: (typeof OUTCOMES)[number] | "sent" | "in_transit") =>
    name !== payment.state
      ? "state"
      : `state now ${flags.length > 0 || name === "failed" ? "bad" : name === "credited" ? "fine" : ""}`;
  return (
    <Card title="Payment state">
      <div className="states" aria-label={`The payment is ${words(payment.state)}`}>
        <span className={payment.state === "sent" ? state("sent") : "state passed"}>Sent</span>
        <i />
        <span className={state("in_transit")}>In transit</span>
        <i />
        <span className="outcomes">
          {OUTCOMES.map((name) => (
            <span key={name} className={state(name)}>
              {words(name)}
            </span>
          ))}
        </span>
      </div>
      {flags.map(({ name, text }) => (
        <p key={name} className="notice error">
          <TriangleAlert size={16} />
          <span>
            <strong>{name}</strong> {text}
          </span>
        </p>
      ))}
      <p className="muted">Last record {dayAndTime(payment.last_event_at)}</p>
    </Card>
  );
}

function Complaint({ detail }: { detail: CaseDetail }) {
  const linked = detail.link_candidates.find((item) => item.payment_id === detail.payment_id);
  return (
    <Card title={detail.complaints.length > 1 ? "Complaints" : "Complaint"}>
      {detail.complaints.map((complaint) => (
        <div key={complaint.id} className="stack">
          <blockquote dir="auto">“{complaint.text}”</blockquote>
          <dl className="details">
            <dt>Received</dt>
            <dd>
              {dayAndTime(complaint.received_at)} by {words(complaint.channel)}
            </dd>
          </dl>
        </div>
      ))}
      <dl className="details">
        <dt>Linked</dt>
        <dd>
          {detail.payment_id
            ? `To this payment, score ${detail.link_score ?? "not recorded"}`
            : `Not yet. ${detail.link_candidates.length} possible payments`}
        </dd>
      </dl>
      {linked && (
        <div className="pills">
          {linked.signals.map((signal) => (
            <Pill key={signal} tone="green">
              ✓ {words(signal)}
            </Pill>
          ))}
        </div>
      )}
    </Card>
  );
}

/** The record as Crow stored it, with the account numbers masked. */
function Record({ event, onClose }: { event: TimelineStep["event"]; onClose: () => void }) {
  const shown = {
    source_event_id: event.source_event_id,
    event_type: event.event_type,
    rail: event.rail,
    occurred_at: event.occurred_at,
    amount: event.amount,
    currency: event.currency,
    sender_institution: event.sender_institution,
    sender_account: masked(event.sender_account),
    beneficiary_institution: event.beneficiary_institution,
    beneficiary_account: masked(event.beneficiary_account),
    rrn: event.rrn,
    stan: event.stan,
    end_to_end_id: event.end_to_end_id,
    response_code: event.response_code,
  };
  return (
    <Dialog title={`Record ${event.source_event_id}`} className="drawer" onClose={onClose}>
      <p className="notice plain">
        <Lock size={16} /> Read-only, as Crow stored it from {words(event.source_system)}. Account
        numbers are masked.
      </p>
      <dl className="details">
        <dt>Received</dt>
        <dd>{dayAndTime(event.ingested_at)}</dd>
        <dt>SHA-256</dt>
        <dd className="hash">{event.raw_payload_sha256}</dd>
      </dl>
      <pre>
        {"{\n"}
        {Object.entries(shown)
          .filter(([, value]) => value != null)
          .map(([name, value]) => (
            <span key={name}>
              {"  "}
              <i>"{name}"</i>: <b>"{value}"</b>
              {"\n"}
            </span>
          ))}
        {"}"}
      </pre>
    </Dialog>
  );
}

const masked = (account: string | null | undefined) =>
  account ? `•••• •••• ${account.slice(-4)}` : null;
