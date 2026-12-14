import { expect, test } from "vitest";

import type { AuditRecord, DraftedReply } from "../src/api/types";
import { readFinding, stepsOf } from "../src/lib/demo";

const START = Date.parse("2026-12-14T13:00:00Z");

function entry(action: string, seconds: number, detail: Record<string, unknown> = {}) {
  return {
    action,
    detail,
    occurred_at: new Date(START + seconds * 1000).toISOString(),
  } as unknown as AuditRecord;
}

const opened = [entry("case.created", 0), entry("case.linked", 0.1)];
const found = (label: string, source = "gemini") =>
  entry("diagnosis.recorded", 2, {
    labels: [label],
    confidence: "0.95",
    source,
    event_ids: ["a", "b", "c"],
  });
const written = [
  entry("draft.verified", 4, { claims: 5 }),
  entry("draft.proposed", 4.2, { written_by: "gemini" }),
];

test("nothing is marked as done before a complaint", () => {
  expect(stepsOf(undefined, undefined).map(({ state }) => state)).toEqual(Array(6).fill("later"));
});

test("shows the step Crow is working on", () => {
  const steps = stepsOf(opened, undefined);

  expect(steps.map(({ state }) => state).slice(0, 3)).toEqual(["done", "working", "later"]);
  expect(steps[0]?.after).toBe("0.1 s");
});

test("stops at the person once the reply is checked", () => {
  const steps = stepsOf([...opened, found("stuck"), ...written], undefined);

  expect(steps[1]?.detail).toBe("AI (gemini), 95% sure, with 3 records as proof.");
  expect(steps[3]?.detail).toBe("5 of 5 match a record.");
  expect(steps[4]).toMatchObject({ name: "Waiting for a person", state: "person" });
  expect(steps[5]?.state).toBe("later");
});

test("one of two approvals is not enough", () => {
  const draft = { status: "awaiting_senior_approval", decisions: [] } as unknown as DraftedReply;
  const steps = stepsOf([...opened, found("stuck"), ...written, entry("draft.approved", 9)], draft);

  expect(steps[4]).toMatchObject({ name: "Waiting for a person", state: "person" });
});

test("a double charge ends with a person and no reply", () => {
  const steps = stepsOf(
    [...opened, found("duplicate"), entry("case.handed_over", 2.1, { reason: "x" })],
    undefined,
  );

  expect(steps.map(({ name }) => name)).toEqual([
    "Payment found",
    "Cause found",
    "Handed over to a person",
  ]);
});

test("says when the rules and not the AI made the finding", () => {
  const entries = [...opened, found("stuck", "rule_baseline")];

  expect(readFinding(entries)?.source).toBe("rule_baseline");
  expect(stepsOf(entries, undefined)[1]?.detail).toContain("Fixed rules");
});
