import { ArrowRight, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { CaseSummary } from "../api/types";
import { canDecide, useSession } from "../auth/session";
import { Tier } from "../components/CaseTable";
import { Band, Pill } from "../components/ui";
import { inView } from "../lib/board";
import { dayAndTime, headline, money, words } from "../lib/format";

export function CaseHeader({ summary }: { summary: CaseSummary }) {
  const { user } = useSession();
  const isWaiting = canDecide(user) && inView(summary, "waiting", user);
  return (
    <section className="card case-header">
      <div className="case-top">
        <div>
          <nav className="crumbs" aria-label="Breadcrumb">
            <Link to="/">Queue</Link> <ChevronRight size={14} /> {summary.reference}
          </nav>
          <div className="case-name">
            <h1>{summary.reference}</h1>
            <span>{headline(summary)}</span>
            <Pill tone={isWaiting ? "blue" : "grey"}>{words(summary.status)}</Pill>
          </div>
        </div>
        {isWaiting && (
          <Link className="chip" to={`/cases/${summary.id}/reply`}>
            Review reply <ArrowRight size={15} />
          </Link>
        )}
      </div>
      <dl className="facts">
        <Fact name="Amount">{summary.amount ? money(summary.amount) : "Not known"}</Fact>
        <Fact name="Route">
          <Route summary={summary} />
        </Fact>
        <Fact name="Customer">
          {summary.customer_reference}, {words(summary.channel)}
        </Fact>
        <Fact name="Finding">{summary.labels.map(words).join(", ") || "None yet"}</Fact>
        <Fact name="Deadline">
          {dayAndTime(summary.deadline_at)}, {words(summary.sla_category)}
        </Fact>
        <Fact name="SLA">
          {summary.closed_at ? (
            <Pill tone={summary.sla_band === "breached" ? "red" : "green"}>
              {summary.sla_band === "breached" ? "Closed late" : "Closed in time"}
            </Pill>
          ) : (
            <Band item={summary} />
          )}
        </Fact>
        <Fact name="Approval">
          {summary.tier ? (
            <>
              <Tier tier={summary.tier} />
              {summary.tier === 1 ? "Single approver" : "Two approvers"}
            </>
          ) : (
            "Not needed yet"
          )}
        </Fact>
      </dl>
    </section>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Route({ summary }: { summary: CaseSummary }) {
  if (summary.rail === null) return "No payment linked";
  const stops = [
    summary.sender_institution,
    summary.rail === "wallet" ? null : summary.rail,
    summary.beneficiary_institution,
  ].filter((stop) => stop !== null);
  return stops.map(words).join(" → ");
}
