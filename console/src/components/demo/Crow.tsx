import { ArrowRight, Check, Hourglass, LoaderCircle, UserRound } from "lucide-react";
import { Link } from "react-router-dom";

import { useCaseAudit, useDrafts, useSummary } from "../../api/queries";
import type { DiagnosisLabel } from "../../api/types";
import { Approval } from "../../case/Approval";
import { type Step, readFinding, stepsOf } from "../../lib/demo";
import { words } from "../../lib/format";
import { Card, Problem } from "../ui";

export function CrowAtRest() {
  return (
    <Card title="Crow at work">
      <Steps steps={stepsOf(undefined, undefined)} />
    </Card>
  );
}

/** Crow working on the complaint, up to the person who approves the reply. */
export function CrowAtWork({ caseId, problem }: { caseId: string; problem: DiagnosisLabel }) {
  const audit = useCaseAudit(caseId);
  const drafts = useDrafts(caseId);
  const summary = useSummary(caseId);
  const draft = drafts.data?.[0];
  const finding = readFinding(audit.data);
  const isDecided = !draft || draft.status === "sent";
  const isRight = finding?.labels.includes(problem);

  return (
    <Card
      title="Crow at work"
      aside={
        <Link className="button" to={`/cases/${caseId}/investigation`}>
          {summary.data?.reference ?? "Open case"} <ArrowRight size={14} />
        </Link>
      }
    >
      <Problem error={audit.error ?? drafts.error ?? summary.error} />
      <div className={isDecided ? "" : "progress"}>
        <div className="stack">
          <Steps steps={stepsOf(audit.data, draft)} />
          {finding && (
            <div className={isRight ? "verdict" : "verdict wrong"}>
              <div>
                <small>Chosen on the phone</small>
                <b>{words(problem)}</b>
              </div>
              <div>
                <small>Crow found</small>
                <b>{finding.labels.map(words).join(", ")}</b>
              </div>
              {isRight ? <Check aria-label="They match" /> : <span>Not the same</span>}
            </div>
          )}
        </div>
        {draft && !isDecided && summary.data && (
          <div className="stack">
            <div className="message">{draft.content}</div>
            <Approval key={draft.id} draft={draft} summary={summary.data} />
          </div>
        )}
      </div>
    </Card>
  );
}

function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="steps">
      {steps.map((step) => (
        <li key={step.name} className={step.state}>
          <span className="step-icon">
            {step.state === "done" && <Check size={15} />}
            {step.state === "working" && <LoaderCircle size={15} className="spin" />}
            {step.state === "person" && <UserRound size={15} />}
            {step.state === "later" && <Hourglass size={13} />}
          </span>
          <div>
            <b>{step.name}</b>
            {step.detail && <small>{step.detail}</small>}
          </div>
          {step.after !== null && <time>{step.after}</time>}
        </li>
      ))}
    </ol>
  );
}
