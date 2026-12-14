import { Bot, Check, Link2, X } from "lucide-react";
import { Link } from "react-router-dom";

import { useBaseline, useCaseAudit } from "../api/queries";
import type { CaseDetail, DraftedReply, PaymentTimeline } from "../api/types";
import { Card, Pill, Problem } from "../components/ui";
import { clock, dayAndTime, words } from "../lib/format";
import { FINDINGS, actionName, eventDetail, eventTitle } from "../lib/story";

// What the backend names the fixed rules that stand in for the investigating model.
const RULES = "rule_baseline";

export function Investigation({
  detail,
  timeline,
  drafts,
}: {
  detail: CaseDetail;
  timeline: PaymentTimeline | undefined;
  drafts: DraftedReply[];
}) {
  const baseline = useBaseline(detail.id, detail.payment_id !== null);
  const audit = useCaseAudit(detail.id);
  const draft = drafts[0];
  const diagnosis = draft?.diagnosis;
  const isByRules = diagnosis?.source === RULES;
  const used = (timeline?.steps ?? []).filter(({ event }) =>
    diagnosis?.event_ids.includes(event.id),
  );
  const steps = audit.data?.filter((entry) => entry.actor.startsWith("agent:")) ?? [];
  const rulesSay = baseline.data?.label;
  const doAgree = rulesSay != null && diagnosis?.labels.includes(rulesSay);

  return (
    <div className="columns main-and-side">
      <section className="card ai-card">
        <header className="card-header">
          <span className="ai-tag">Investigator agent</span>
          {diagnosis && (
            <span className="card-note">
              {isByRules ? "Found by fixed rules" : diagnosis.source},{" "}
              {dayAndTime(draft.created_at)}
            </span>
          )}
        </header>
        {!diagnosis && <p className="muted">There is no finding for this case yet.</p>}
        {diagnosis && (
          <div className="diagnosis">
            <div>
              <p className="muted">Diagnosis</p>
              {diagnosis.labels.map((label) => (
                <div key={label}>
                  <h2>{FINDINGS[label].title}</h2>
                  <p>{FINDINGS[label].detail}</p>
                </div>
              ))}
            </div>
            {!isByRules && (
              <p className="confidence">
                <strong>{Math.round(Number(diagnosis.confidence) * 100)}%</strong>
                <small>confidence</small>
              </p>
            )}
          </div>
        )}
        {used.length > 0 && (
          <>
            <p className="muted">Evidence the agent relied on</p>
            <div className="evidence">
              {used.map(({ event }) => (
                <Link key={event.id} to={`/cases/${detail.id}/timeline#${event.id}`}>
                  <span className="round">
                    <Link2 size={16} />
                  </span>
                  <span>
                    <b>{eventTitle(event)}</b>
                    <span>{eventDetail(event)}</span>
                  </span>
                  <code>{clock(event.occurred_at)}</code>
                </Link>
              ))}
            </div>
          </>
        )}
        <Problem error={baseline.error} />
        {baseline.data && (
          <p className="baseline">
            <span>Rule-based baseline for the same case</span>
            <b>{rulesSay ? words(rulesSay) : "Too early to tell"}</b>
            {diagnosis && !isByRules && rulesSay && (
              <Pill tone={doAgree ? "green" : "yellow"}>
                {doAgree ? <Check size={13} /> : <X size={13} />}
                {doAgree ? "Agrees" : "Disagrees"}
              </Pill>
            )}
          </p>
        )}
        {isByRules && (
          <p className="muted">
            The finding came from the same rules, so this is not an independent check.
          </p>
        )}
      </section>
      <Card title="What the agents did">
        <Problem error={audit.error} />
        {steps.length === 0 && <p className="muted">Nothing yet.</p>}
        <div>
          {steps.map((entry) => (
            <div className="row" key={entry.seq}>
              <span className="tile purple">
                <Bot size={15} />
              </span>
              <div>
                <b>{actionName(entry.action)}</b>
                <small>{words(entry.actor.replace("agent:", ""))}</small>
              </div>
              <span className="muted">{clock(entry.occurred_at)}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
