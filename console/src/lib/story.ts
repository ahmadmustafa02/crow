/** Plain words for what the records show. Nothing here says more than its record does. */

import type { DiagnosisLabel, PaymentTimeline, TimelineStep } from "../api/types";
import { clock, endingIn, money, words } from "./format";

type Event = TimelineStep["event"];

const bankOf = (event: Event) =>
  event.beneficiary_institution ? words(event.beneficiary_institution) : "the receiving bank";

export function eventTitle(event: Event): string {
  switch (event.event_type) {
    case "initiated":
      return "Transfer started";
    case "debited":
      return `${words(event.sender_institution)} account debited`;
    case "forwarded":
      return `Forwarded to ${bankOf(event)}`;
    case "credited":
      return `Credited at ${bankOf(event)}`;
    case "failed":
      return "Transfer failed";
    case "timed_out":
      return `${bankOf(event)} did not answer`;
    case "reversed":
      return "Money returned to the sender";
  }
}

export function eventDetail(event: Event): string {
  const source = words(event.source_system);
  switch (event.event_type) {
    case "debited":
      return `${source} shows ${money(event.amount)} leaving the account ${endingIn(event.sender_account)}`;
    case "timed_out":
      return `${source} reported no response in time`;
    default:
      return `${source} reported ${money(event.amount)}`;
  }
}

export interface Route {
  debitedAt: string | null;
  forwardedAt: string | null;
  /** What became of it, in a few words. */
  outcome: string;
  isDelivered: boolean;
  hasSwitch: boolean;
}

export function routeOf({ payment, steps }: PaymentTimeline): Route {
  const last = (type: Event["event_type"]) =>
    steps.findLast(({ event }) => event.event_type === type)?.event;
  const at = (event: Event | undefined) => (event ? clock(event.occurred_at) : null);
  const timedOut = last("timed_out");
  const outcomes: Record<PaymentTimeline["payment"]["state"], string> = {
    credited: `Credited at ${at(last("credited"))}`,
    reversed: `Returned at ${at(last("reversed"))}`,
    failed: `Failed at ${at(last("failed"))}`,
    in_transit: timedOut ? `No answer by ${at(timedOut)}` : "No outcome reported yet",
    sent: "Not forwarded yet",
  };
  return {
    debitedAt: at(last("debited")),
    forwardedAt: at(last("forwarded")),
    outcome: outcomes[payment.state],
    isDelivered: payment.state === "credited",
    hasSwitch: payment.rail !== "wallet",
  };
}

export const FINDINGS: Record<DiagnosisLabel, { title: string; detail: string }> = {
  stuck: {
    title: "The payment is stuck",
    detail:
      "It left the sender, and no credit, failure or reversal was reported within the time allowed.",
  },
  reversed: {
    title: "The payment was reversed",
    detail: "The records show the money being returned to the sender.",
  },
  credited_late: {
    title: "The payment arrived late",
    detail: "The records show a credit, but after the time allowed.",
  },
  duplicate: {
    title: "The customer may have been charged twice",
    detail: "The records show two matching debits close together.",
  },
  no_fault: {
    title: "The payment arrived normally",
    detail: "The records show a credit within the time allowed.",
  },
};

const ACTIONS: Record<string, string> = {
  "case.created": "Complaint received, case opened",
  "case.linked": "Complaint linked to a payment",
  "case.handed_over": "Handed over to a person",
  "case.resolved": "Case resolved",
  "diagnosis.recorded": "Finding made",
  "draft.verified": "Reply checked against the records",
  "draft.blocked": "Reply blocked: a statement has no proof",
  "draft.proposed": "Reply written",
  "draft.approved": "Reply approved",
  "draft.rejected": "Reply rejected",
  "draft.superseded": "Reply not sent: the payment changed after it was written",
  "reply.sent": "Reply marked as sent",
  "evidence.exported": "Evidence pack created",
  "evidence.downloaded": "Evidence pack downloaded",
};

export const actionName = (action: string) => ACTIONS[action] ?? words(action.replaceAll(".", " "));
