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
  const claims = draft.sentences.filter((sentence) => sentence.event_type !== null);
  const events = new Map(timeline?.steps.map(({ event }) => [event.id, event]));

  return (
    <>
      <div className="columns thirds">
        <Card
          title="What the customer will receive"
          aside={<Pill tone="green">{words(draft.channel)}</Pill>}
        >
          <div className="phone">
            <Message draft={draft} />
          </div>
          <p className="muted small">{draft.content.length} characters</p>
        </Card>
        <Card
          title="Why each sentence is true"
          aside={<Pill tone="green">{Math.round(Number(draft.grounding_rate) * 100)}% backed</Pill>}
        >
          {claims.map((claim, index) => (
            <div className="row" key={claim.text}>
              <span className="number">{index + 1}</span>
              <div>
                {claim.event_ids?.map((id) => {
                  const event = events.get(id);
                  return (
                    <div key={id}>
                      <b>{event ? eventTitle(event) : "Record not found"}</b>
                      {event && (
                        <small>
                          {words(event.source_system)}, {clock(event.occurred_at)}, record{" "}
                          {event.source_event_id}
                        </small>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </Card>
        {/* A new draft gets a new panel, so a half-written rejection cannot carry over. */}
        <Approval key={draft.id} draft={draft} summary={summary} />
      </div>
      {earlier.length > 0 && (
        <Card title="Earlier drafts">
          {earlier.map((old) => (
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
      )}
    </>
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
          {sentence.event_type === null ? (
            sentence.text
          ) : (
            <>
              <span className="claim">{sentence.text}</span>
              <sup>{++claims}</sup>
            </>
          )}
        </span>
      ))}
    </div>
  );
}
