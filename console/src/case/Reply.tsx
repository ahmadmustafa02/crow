import { Check, CircleCheck, MessageSquare, TriangleAlert } from "lucide-react";

import type { CaseSummary, DraftedReply, PaymentTimeline } from "../api/types";
import { Card, Pill } from "../components/ui";
import { clock, dayAndTime, words } from "../lib/format";
import { eventTitle } from "../lib/story";
import { Approval } from "./Approval";

export function Reply({
  summary,
  timeline,
  drafts,
}: {
  summary: CaseSummary;
  timeline: PaymentTimeline | undefined;
  drafts: DraftedReply[];
}) {
  const [draft, ...earlier] = drafts;
  if (!draft) {
    return (
      <Card title="No reply yet">
        <p>
          {summary.status === "investigating" || summary.status === "drafting"
            ? "Crow is still working on it. The reply will appear here."
            : "Crow has not drafted a reply for this case. A person has to handle it."}
        </p>
      </Card>
    );
  }
  return (
    <div className="columns main-and-side">
      <div className="stack">
        <section className="card ai-card">
          <header className="card-header">
            <span className="ai-tag">Drafted reply</span>
            <span className="card-note">{dayAndTime(draft.created_at)}</span>
          </header>
          <p className="reply-facts">
            <MessageSquare size={14} /> {words(draft.channel)}
            <span>{draft.content.length} characters</span>
          </p>
          <Message draft={draft} />
          <p className="muted">
            Each number points to the record that proves the sentence, listed under Verification.
          </p>
        </section>
        {earlier.length > 0 && <Earlier drafts={earlier} />}
      </div>
      <div className="stack">
        {/* A new draft gets a new panel, so a half-written rejection cannot carry over. */}
        <Approval key={draft.id} draft={draft} summary={summary} />
        <Verification draft={draft} timeline={timeline} />
      </div>
    </div>
  );
}

function Verification({
  draft,
  timeline,
}: {
  draft: DraftedReply;
  timeline: PaymentTimeline | undefined;
}) {
  const claims = draft.sentences.filter((sentence) => sentence.event_type !== null);
  const proved = claims.filter((sentence) => sentence.event_ids.length > 0).length;
  const events = new Map(timeline?.steps.map(({ event }) => [event.id, event]));
  const isGrounded = Number(draft.grounding_rate) === 1;
  return (
    <Card
      title="Verification"
      aside={
        <Pill tone={isGrounded ? "green" : "yellow"}>
          {isGrounded ? <CircleCheck size={13} /> : <TriangleAlert size={13} />}
          {isGrounded ? "Grounded" : "Not grounded"}
        </Pill>
      }
    >
      <p className="grounding">
        <strong>{Math.round(Number(draft.grounding_rate) * 100)}%</strong> {proved} of{" "}
        {claims.length} factual statements cite evidence
      </p>
      <ol className="claims">
        {claims.map((claim) => (
          <li key={claim.text}>
            <Check size={16} />
            <div>
              {claim.text}
              {claim.event_ids.map((id) => {
                const event = events.get(id);
                return (
                  <small key={id}>
                    {event
                      ? `${eventTitle(event)}, ${clock(event.occurred_at)}, ${event.source_event_id}`
                      : "Record not found"}
                  </small>
                );
              })}
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}

function Earlier({ drafts }: { drafts: DraftedReply[] }) {
  return (
    <Card title="Earlier drafts">
      {drafts.map((old) => (
        <div className="row" key={old.id}>
          <div>
            <p>{old.content}</p>
            {old.status === "superseded" && (
              <small>Not sent, because the payment changed after it was written.</small>
            )}
            {old.decisions.map((decision) => (
              <small key={decision.decided_at}>
                {decision.decision === "reject" ? "Rejected" : "Approved"} by{" "}
                {decision.approver_name}, {dayAndTime(decision.decided_at)}
                {decision.reason && `. ${words(decision.reason)}`}
                {decision.comment && `: ${decision.comment}`}
              </small>
            ))}
          </div>
          <Pill tone="red">{words(old.status)}</Pill>
        </div>
      ))}
    </Card>
  );
}

/** The text itself, with each stated fact numbered. */
function Message({ draft }: { draft: DraftedReply }) {
  const { sentences, content } = draft;
  // What is approved is the content. If the sentences ever differ from it, show the content.
  if (sentences.map((sentence) => sentence.text).join(" ") !== content) {
    return <div className="message">{content}</div>;
  }
  let claims = 0;
  return (
    <div className="message">
      {sentences.map((sentence, index) => (
        <span key={index}>
          {index > 0 && " "}
          {sentence.text}
          {sentence.event_type !== null && <sup>{++claims}</sup>}
        </span>
      ))}
    </div>
  );
}
