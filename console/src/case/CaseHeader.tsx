import { ArrowLeft, ArrowLeftRight, Landmark, Wallet } from "lucide-react";
import { Link } from "react-router-dom";

import type { CaseSummary, PaymentTimeline } from "../api/types";
import { Pill } from "../components/ui";
import { BAND_NAMES, dayAndTime, duration, headline, words } from "../lib/format";
import { routeOf } from "../lib/story";

export function CaseHeader({
  summary,
  timeline,
}: {
  summary: CaseSummary;
  timeline: PaymentTimeline | undefined;
}) {
  return (
    <section className="card">
      <div className="case-top">
        <div>
          <nav className="crumbs" aria-label="Breadcrumb">
            <Link to="/">
              <ArrowLeft size={13} /> Queue
            </Link>
            / <b>{summary.reference}</b>
          </nav>
          <h1>{headline(summary)}</h1>
          <div className="pills">
            <Pill tone="blue">{words(summary.status)}</Pill>
            {summary.labels.map((label) => (
              <Pill key={label} tone="red">
                {words(label)}
              </Pill>
            ))}
            {summary.tier && (
              <Pill>{summary.tier === 1 ? "Tier 1, one approver" : "Tier 2, two approvers"}</Pill>
            )}
            <Pill>{words(summary.sla_category)}</Pill>
            <span className="muted">
              {summary.customer_reference}, {words(summary.channel)},{" "}
              {dayAndTime(summary.received_at)}
            </span>
          </div>
        </div>
        <Countdown summary={summary} />
      </div>
      {timeline && <RouteStrip timeline={timeline} />}
    </section>
  );
}

function Countdown({ summary }: { summary: CaseSummary }) {
  if (summary.closed_at) {
    const isLate = summary.sla_band === "breached";
    return (
      <div className="countdown">
        <span className={`bar ${isLate ? "breached" : "normal"}`}>
          {isLate ? "Closed late" : "Closed in time"}
        </span>
        <span className="muted">{dayAndTime(summary.closed_at)}</span>
      </div>
    );
  }
  const time = duration(summary.remaining_seconds);
  return (
    <div className="countdown">
      <span className={`bar ${summary.sla_band}`} title={BAND_NAMES[summary.sla_band]}>
        {summary.sla_band === "breached" ? `${time} late` : `${time} left`}
      </span>
      <span className="muted">SBP deadline {dayAndTime(summary.deadline_at)}</span>
    </div>
  );
}

function RouteStrip({ timeline }: { timeline: PaymentTimeline }) {
  const { payment } = timeline;
  const route = routeOf(timeline);
  return (
    <div className="route">
      <div className="stop">
        <span className="tile wallet">
          <Wallet size={20} />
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
              <ArrowLeftRight size={20} />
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
        <div>
          <b>
            {payment.beneficiary_institution
              ? words(payment.beneficiary_institution)
              : "Receiving bank"}
          </b>
          <small>{route.outcome}</small>
        </div>
        <span className={route.isDelivered ? "tile green" : "tile missing"}>
          <Landmark size={20} />
        </span>
      </div>
    </div>
  );
}
