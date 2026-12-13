import {
  ArrowRight,
  Check,
  CircleX,
  type LucideIcon,
  MessageCircle,
  Send,
  TriangleAlert,
  Undo2,
  Wallet,
} from "lucide-react";
import { type ReactNode, useEffect } from "react";
import { useLocation } from "react-router-dom";

import type { CaseDetail, PaymentTimeline, TimelineStep } from "../api/types";
import { Card, Pill, type Tone } from "../components/ui";
import { clock, dayAndTime, words } from "../lib/format";
import { eventDetail, eventTitle } from "../lib/story";

const LOOKS: Record<TimelineStep["event"]["event_type"], { Icon: LucideIcon; tone: Tone }> = {
  initiated: { Icon: Send, tone: "blue" },
  debited: { Icon: Wallet, tone: "blue" },
  forwarded: { Icon: ArrowRight, tone: "purple" },
  credited: { Icon: Check, tone: "green" },
  failed: { Icon: CircleX, tone: "red" },
  timed_out: { Icon: CircleX, tone: "red" },
  reversed: { Icon: Undo2, tone: "yellow" },
};

interface Entry {
  key: string;
  at: string;
  Icon: LucideIcon;
  tone: Tone;
  title: string;
  detail: string;
  more?: ReactNode;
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
  useEffect(() => {
    if (chosen) document.getElementById(chosen)?.scrollIntoView({ block: "center" });
  }, [chosen]);

  const entries: Entry[] = [
    ...(timeline?.steps ?? []).map((step) => ({
      key: step.event.id,
      at: step.event.occurred_at,
      ...LOOKS[step.event.event_type],
      title: eventTitle(step.event),
      detail: eventDetail(step.event),
      more: <Record step={step} />,
    })),
    ...detail.complaints.map((complaint) => ({
      key: complaint.id,
      at: complaint.received_at,
      Icon: MessageCircle,
      tone: "green" as const,
      title: `Complaint by ${words(complaint.channel)}`,
      detail: complaint.text,
    })),
  ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));

  return (
    <div className="columns main-and-side">
      <Card title="Everything that happened, in order">
        <ol className="timeline">
          {entries.map(({ key, at, Icon, tone, title, detail: text, more }) => (
            <li key={key} id={key} className={key === chosen ? "chosen" : ""}>
              <time dateTime={at} title={dayAndTime(at)}>
                {clock(at)}
              </time>
              <span className={`tile ${tone}`}>
                <Icon size={16} />
              </span>
              <div>
                <b>{title}</b>
                <p className="muted">{text}</p>
                {more}
              </div>
            </li>
          ))}
        </ol>
      </Card>
      <div className="stack">
        {timeline && <WhereItIs timeline={timeline} />}
        <LinkScore detail={detail} />
      </div>
    </div>
  );
}

function Record({ step: { event, state, is_anomaly } }: { step: TimelineStep }) {
  return (
    <details>
      <summary>Source record</summary>
      <dl className="details">
        <dt>Record</dt>
        <dd>{event.source_event_id}</dd>
        {event.rrn && (
          <>
            <dt>RRN</dt>
            <dd>{event.rrn}</dd>
          </>
        )}
        {event.stan && (
          <>
            <dt>STAN</dt>
            <dd>{event.stan}</dd>
          </>
        )}
        {event.end_to_end_id && (
          <>
            <dt>End-to-end ID</dt>
            <dd>{event.end_to_end_id}</dd>
          </>
        )}
        <dt>Payment state after it</dt>
        <dd>
          {words(state)}
          {is_anomaly && ". This outcome was not possible at that point, so it was not applied."}
        </dd>
        {event.correlation_score && (
          <>
            <dt>Matched to this payment by</dt>
            <dd>
              {event.correlation_signals.map(words).join(", ")} (score {event.correlation_score})
            </dd>
          </>
        )}
        <dt>SHA-256</dt>
        <dd className="hash">{event.raw_payload_sha256}</dd>
      </dl>
    </details>
  );
}

function WhereItIs({ timeline: { payment } }: { timeline: PaymentTimeline }) {
  const flags = [
    payment.is_stuck && "Stuck: no outcome within the time allowed",
    payment.is_duplicate && "Possible duplicate: a matching debit is close in time",
    payment.has_amount_mismatch && "Amounts differ between the records",
    payment.has_anomaly && "A record reported an outcome that was not possible",
  ].filter((flag) => flag !== false);
  return (
    <Card title="Where it is now">
      <div className="fact">
        <span className={`tile ${flags.length > 0 ? "red" : "green"}`}>
          {flags.length > 0 ? <TriangleAlert size={20} /> : <Check size={20} />}
        </span>
        <div>
          <span className="finding">{words(payment.state)}</span>
          <p className="muted">Last record {dayAndTime(payment.last_event_at)}</p>
        </div>
      </div>
      {flags.map((flag) => (
        <p key={flag}>{flag}</p>
      ))}
    </Card>
  );
}

function LinkScore({ detail }: { detail: CaseDetail }) {
  const linked = detail.link_candidates.find((item) => item.payment_id === detail.payment_id);
  return (
    <Card title="How the complaint was linked">
      {detail.payment_id === null && (
        <p>
          Not linked to a payment.{" "}
          {detail.link_candidates.length > 0 &&
            `${detail.link_candidates.length} possible payments need a person to check them.`}
        </p>
      )}
      {linked && (
        <>
          <p>These details in the complaint agree with the payment:</p>
          <div className="pills">
            {linked.signals.map((signal) => (
              <Pill key={signal} tone="green">
                {words(signal)}
              </Pill>
            ))}
          </div>
        </>
      )}
      {detail.payment_id && detail.link_score && (
        <div className="card-header">
          <span className="muted">Total match</span>
          <b>{detail.link_score} of 1.00</b>
        </div>
      )}
    </Card>
  );
}
