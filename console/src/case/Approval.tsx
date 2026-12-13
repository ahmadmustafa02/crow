import { Check, Send, TriangleAlert } from "lucide-react";
import { type FormEvent, useState } from "react";

import { useDecide } from "../api/queries";
import type { CaseSummary, DraftedReply, RejectionReason, User } from "../api/types";
import { canDecide, useSession } from "../auth/session";
import { Card, Problem } from "../components/ui";
import { dayAndTime } from "../lib/format";

// BR-10.
const REASONS: Record<RejectionReason, string> = {
  wrong_diagnosis: "Wrong diagnosis",
  inaccurate_facts: "Inaccurate facts",
  inappropriate_tone: "Inappropriate tone",
  missing_information: "Missing information",
  other: "Other",
};
const MIN_OTHER_COMMENT = 10;

// BR-7.
const TRIGGERS: Record<DraftedReply["tier_triggers"][number], string> = {
  high_value: "The amount is PKR 100,000 or more",
  low_confidence: "The finding is not certain enough",
  repeat_disputes: "The customer has complained repeatedly",
  several_labels: "There is more than one finding",
  flagged_text: "The complaint may contain instructions to an AI",
};

export function Approval({ draft, summary }: { draft: DraftedReply; summary: CaseSummary }) {
  const { user } = useSession();
  const decide = useDecide(draft);
  const [isRejecting, setIsRejecting] = useState(false);
  const waitingFor = whyNot(draft, summary, user);

  return (
    <Card title={canDecide(user) ? "Your approval" : "Approval"} className="decide">
      <ul className="checks">
        <li>
          {Number(draft.grounding_rate) === 1 ? <Passed /> : <Attention />}
          {Number(draft.grounding_rate) === 1
            ? "Every stated fact matches a record"
            : "Some statements have no proof"}
        </li>
        {draft.tier_triggers.map((trigger) => (
          <li key={trigger}>
            <Attention /> {TRIGGERS[trigger]}
          </li>
        ))}
        <li>
          {draft.tier === 1 ? <Passed /> : <Attention />}
          {draft.tier === 1 ? "One approval is enough" : "Two people have to approve it"}
        </li>
      </ul>
      {draft.decisions.map((decision) => (
        <p key={decision.decided_at} className="muted">
          {decision.decision === "approve" ? "Approved" : "Rejected"} by {decision.approver_name},{" "}
          {dayAndTime(decision.decided_at)}
        </p>
      ))}
      <Problem error={decide.error} />
      {waitingFor && <p className="notice">{waitingFor}</p>}
      {!waitingFor && !isRejecting && (
        <>
          <button
            className="button primary large"
            disabled={decide.isPending}
            onClick={() => decide.mutate({ kind: "approve" })}
          >
            <Send size={16} />
            {draft.tier === 2 && draft.status === "awaiting_approval"
              ? "Approve and pass on"
              : "Approve and send"}
          </button>
          <button
            className="button"
            disabled={decide.isPending}
            onClick={() => setIsRejecting(true)}
          >
            Reject
          </button>
          <p className="muted small">
            Your approval covers exactly the text shown here. If it has changed, the approval is
            refused.
          </p>
        </>
      )}
      {!waitingFor && isRejecting && (
        <Rejection
          isBusy={decide.isPending}
          onCancel={() => setIsRejecting(false)}
          onReject={(reason, comment) => decide.mutate({ kind: "reject", reason, comment })}
        />
      )}
    </Card>
  );
}

function Rejection({
  isBusy,
  onCancel,
  onReject,
}: {
  isBusy: boolean;
  onCancel: () => void;
  onReject: (reason: RejectionReason, comment: string | null) => void;
}) {
  const [reason, setReason] = useState<RejectionReason | "">("");
  const [comment, setComment] = useState("");
  const isComplete =
    reason !== "" && (reason !== "other" || comment.trim().length >= MIN_OTHER_COMMENT);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (reason !== "" && isComplete) onReject(reason, comment.trim() || null);
  }

  return (
    <form className="reject" onSubmit={submit}>
      <label>
        Why are you rejecting it?
        <select
          value={reason}
          onChange={(event) => setReason(event.target.value as RejectionReason | "")}
        >
          <option value="">Choose a reason</option>
          {Object.entries(REASONS).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <label>
        {reason === "other"
          ? `Explain, at least ${MIN_OTHER_COMMENT} characters`
          : "Comment (optional)"}
        <textarea
          rows={3}
          maxLength={1000}
          value={comment}
          onChange={(event) => setComment(event.target.value)}
        />
      </label>
      <div className="pair">
        <button type="button" className="button" onClick={onCancel}>
          Cancel
        </button>
        <button className="button primary" disabled={!isComplete || isBusy}>
          Reject reply
        </button>
      </div>
    </form>
  );
}

/** Why this person cannot decide now, or null if they can. The API checks the same things. */
function whyNot(draft: DraftedReply, summary: CaseSummary, user: User): string | null {
  switch (draft.status) {
    case "approved":
      return "Approved. Crow is completing the case.";
    case "sent":
      return "Marked as sent. This build records the reply but does not deliver it.";
    case "rejected":
      return summary.status === "manual_handling"
        ? "Rejected. A person has to handle this case now."
        : "Rejected. Crow is writing it again.";
    case "superseded":
      return summary.status === "manual_handling"
        ? "Not sent, because the payment changed. A person has to handle this case now."
        : "Not sent, because the payment changed. Crow is writing it again.";
    case "awaiting_senior_approval":
      if (user.role !== "senior_approver") return "Waiting for a senior approver.";
      if (draft.decisions.some((decision) => decision.approver_id === user.id)) {
        return "You gave the first approval. The second has to come from someone else.";
      }
      return null;
    case "awaiting_approval":
      return canDecide(user) ? null : "Waiting for an officer’s approval.";
  }
}

const Passed = () => (
  <span className="tile green">
    <Check size={14} />
  </span>
);
const Attention = () => (
  <span className="tile yellow">
    <TriangleAlert size={13} />
  </span>
);
