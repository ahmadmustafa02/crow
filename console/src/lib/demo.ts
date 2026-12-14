/** What the live demo shows, read from the same audit log that every case has. */

import type { AuditRecord, DemoPayment, DiagnosisLabel, DraftedReply } from "../api/types";

export const BANKS: DemoPayment["bank"][] = ["HBL", "UBL", "MCB", "MEEZAN", "ALFALAH"];

// They fit every problem, so that they do not give the answer away.
export const SUGGESTIONS = [
  "Paise kat gaye hain, mujhe batayein kya hua?",
  "میری رقم کا کیا ہوا؟ براہ کرم چیک کریں۔",
  "Something is wrong with my transfer. Please check it.",
];

export const PROBLEMS: Record<DiagnosisLabel, string> = {
  stuck: "The bank never answers",
  reversed: "It fails and the money comes back",
  credited_late: "It arrives, but hours late",
  duplicate: "The customer is charged twice",
  no_fault: "Nothing, it arrives normally",
};

const KEY = "crow-demo-phone";

// Kept for the tab, because a large payment needs a second person to sign in and approve it.
export const keepCode = (code: string) => sessionStorage.setItem(KEY, code);
export const keptCode = () => sessionStorage.getItem(KEY);
export const forgetCode = () => sessionStorage.removeItem(KEY);

/** A phone cannot reach a Crow that only runs on this computer. */
export const isOnlyHere = (hostname: string) =>
  ["localhost", "127.0.0.1", "[::1]"].includes(hostname);

export interface Finding {
  labels: DiagnosisLabel[];
  confidence: number;
  source: string;
  records: number;
}

export function readFinding(entries: AuditRecord[] | undefined): Finding | null {
  const detail = entries?.findLast(({ action }) => action === "diagnosis.recorded")?.detail;
  if (!detail) return null;
  return {
    labels: detail.labels as DiagnosisLabel[],
    confidence: Number(detail.confidence),
    source: String(detail.source),
    records: (detail.event_ids as string[]).length,
  };
}

export interface Step {
  name: string;
  detail: string | null;
  state: "done" | "working" | "person" | "later";
  /** Time since the complaint arrived, e.g. 3.2 s. */
  after: string | null;
}

const byWhom = (source: string, otherwise: string) =>
  source === "rule_baseline" || source === "template" ? otherwise : `AI (${source})`;

export function stepsOf(
  entries: AuditRecord[] | undefined,
  draft: DraftedReply | undefined,
): Step[] {
  const last = (...actions: string[]) =>
    entries?.findLast(({ action }) => actions.includes(action));
  const start = entries?.find(({ action }) => action === "case.created");
  const after = (entry: AuditRecord | undefined) => {
    if (!start || !entry) return null;
    const seconds = (Date.parse(entry.occurred_at) - Date.parse(start.occurred_at)) / 1000;
    return seconds < 60 ? `${seconds.toFixed(1)} s` : `${Math.round(seconds / 60)} min`;
  };

  const finding = readFinding(entries);
  const verified = last("draft.verified");
  const proposed = last("draft.proposed");
  const handedOver = last("case.handed_over");
  const decided = last("draft.approved");
  const sent = last("reply.sent");
  const blocked = entries?.filter(({ action }) => action === "draft.blocked").length ?? 0;

  const steps: { name: string; entry: AuditRecord | undefined; detail: string | null }[] = [
    {
      name: "Payment found",
      entry: last("case.linked"),
      detail: "Crow matched the complaint to one payment.",
    },
    {
      name: "Cause found",
      entry: last("diagnosis.recorded"),
      detail:
        finding &&
        `${byWhom(finding.source, "Fixed rules, because the AI was not available")}, ` +
          `${Math.round(finding.confidence * 100)}% sure, with ${finding.records} record${finding.records === 1 ? "" : "s"} as proof.`,
    },
  ];
  if (handedOver) {
    return [
      ...steps.map(({ name, entry, detail }) => ({
        name,
        detail: entry ? detail : null,
        state: entry ? ("done" as const) : ("later" as const),
        after: after(entry),
      })),
      {
        name: "Handed over to a person",
        detail: finding?.labels.includes("duplicate")
          ? "A person always answers about a double charge."
          : "Crow was not sure enough, so it does not write a reply.",
        state: "person",
        after: after(handedOver),
      },
    ];
  }
  steps.push(
    {
      name: "Reply written",
      entry: proposed,
      detail: proposed
        ? `${byWhom(String(proposed.detail.written_by), "Approved template, because the AI was not available")}.`
        : null,
    },
    {
      name: "Every statement checked",
      entry: proposed && verified,
      detail: verified
        ? `${String(verified.detail.claims)} of ${String(verified.detail.claims)} match a record.` +
          (blocked > 0 ? ` ${blocked} earlier draft${blocked > 1 ? "s" : ""} blocked.` : "")
        : null,
    },
    {
      name: "Approved by a person",
      entry: draft?.status === "awaiting_senior_approval" ? undefined : decided,
      detail: decided
        ? (draft?.decisions.map((one) => one.approver_name).join(", ") ?? null)
        : null,
    },
    { name: "Reply sent", entry: sent, detail: "It is on the customer’s phone." },
  );

  const current = entries ? steps.findIndex(({ entry }) => !entry) : -1;
  return steps.map(({ name, entry, detail }, index) => {
    const isWaiting = index === current && name === "Approved by a person";
    return {
      name: isWaiting ? "Waiting for a person" : name,
      detail: isWaiting
        ? draft?.status === "awaiting_senior_approval"
          ? "A different senior approver has to approve it too."
          : "Crow has stopped. Nothing is sent without approval."
        : entry
          ? detail
          : null,
      state: entry ? "done" : isWaiting ? "person" : index === current ? "working" : "later",
      after: after(entry),
    };
  });
}
