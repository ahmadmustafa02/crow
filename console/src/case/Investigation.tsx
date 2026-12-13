import { Link } from "react-router-dom";

import { useBaseline, useCaseAudit } from "../api/queries";
import type { CaseDetail, DraftedReply, PaymentTimeline } from "../api/types";
import { Card, Pill, Problem } from "../components/ui";
import { clock, words } from "../lib/format";
import { actionName, eventTitle, FINDINGS } from "../lib/story";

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
  const diagnosis = drafts[0]?.diagnosis;
  const isByRules = diagnosis?.source === RULES;
  const used = (timeline?.steps ?? []).filter(({ event }) =>
    diagnosis?.event_ids.includes(event.id),
  );
  const steps = audit.data?.filter((entry) => entry.actor.startsWith("agent:")) ?? [];

  return (
    <div className="columns main-and-side">
      <div className="stack">
        <Card
          title="Crow’s finding"
          aside={
            diagnosis && (
              <Pill tone={isByRules ? "grey" : "purple"}>
                {isByRules ? "Found by fixed rules" : `Found by ${diagnosis.source}`}
              </Pill>
            )
          }
        >
          {!diagnosis && <p className="muted">There is no finding for this case yet.</p>}
          {diagnosis?.labels.map((label) => (
            <div key={label}>
              <p className="finding">{FINDINGS[label].title}</p>
              <p>{FINDINGS[label].detail}</p>
            </div>
          ))}
          {used.length > 0 && <p className="muted small">Records it used</p>}
          {used.map(({ event }, index) => (
            <div className="row" key={event.id}>
              <span className="number">{index + 1}</span>
              <div>{eventTitle(event)}</div>
              <Link to={`/cases/${detail.id}/timeline#${event.id}`}>
                {clock(event.occurred_at)}
              </Link>
            </div>
          ))}
        </Card>
        <Card title="What the agents did">
          <Problem error={audit.error} />
          {steps.length === 0 && <p className="muted">Nothing yet.</p>}
          {steps.map((entry) => (
            <div className="row" key={entry.seq}>
              <div>
                <b>{actionName(entry.action)}</b>
                <small>{words(entry.actor.replace("agent:", ""))}</small>
              </div>
              <span className="muted">{clock(entry.occurred_at)}</span>
            </div>
          ))}
        </Card>
      </div>
      <div className="stack">
        <Card title="How sure">
          {diagnosis && !isByRules ? (
            <p className="finding">{Math.round(Number(diagnosis.confidence) * 100)}%</p>
          ) : (
            <p>
              {diagnosis
                ? "Not measured. Fixed rules either apply or they do not."
                : "Nothing to measure yet."}
            </p>
          )}
        </Card>
        <Card title="Second opinion">
          <Problem error={baseline.error} />
          {baseline.data && (
            <p>
              The fixed rules say now:{" "}
              <b>{baseline.data.label ? words(baseline.data.label) : "too early to tell"}</b>
            </p>
          )}
          {isByRules && (
            <p className="muted">
              The finding came from the same rules, so this is not an independent check until the
              investigating model is connected.
            </p>
          )}
        </Card>
      </div>
    </div>
  );
}
