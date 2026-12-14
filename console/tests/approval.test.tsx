import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { CaseSummary, DraftedReply, User } from "../src/api/types";
import { SessionContext } from "../src/auth/session";
import { Approval } from "../src/case/Approval";

const HASH = "a".repeat(64);
const DRAFT: DraftedReply = {
  id: "d1",
  case_id: "c1",
  status: "awaiting_approval",
  channel: "whatsapp",
  content: "PKR 45,000 left your account.",
  content_hash: HASH,
  sentences: [],
  diagnosis: { labels: ["stuck"], confidence: "0.90", event_ids: [], source: "rule_baseline" },
  grounding_rate: "1.00",
  tier: 1,
  tier_triggers: [],
  created_at: "2026-10-20T06:15:00Z",
  decisions: [],
};
const SUMMARY = { id: "c1", status: "awaiting_approval" } as CaseSummary;

// The test browser has no windows over the page.
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.open = true;
};
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
  this.open = false;
};

const fetchMock = vi.fn<typeof fetch>();
beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => Response.json(DRAFT));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

function show(role: User["role"], draft: Partial<DraftedReply> = {}) {
  const user: User = { id: "u1", name: "Someone", email: "s@example.com", role };
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SessionContext.Provider value={{ user, isActive: true, signOut: async () => {} }}>
        <Approval draft={{ ...DRAFT, ...draft }} summary={SUMMARY} />
      </SessionContext.Provider>
    </QueryClientProvider>,
  );
}
const button = (name: string) => screen.queryByRole<HTMLButtonElement>("button", { name });
const sent = () => {
  const [path, init] = fetchMock.mock.calls[0] ?? [];
  return { path, body: JSON.parse(String(init?.body)) as unknown };
};

test("approving sends the hash of the text that was shown", async () => {
  show("officer");

  await userEvent.click(screen.getByRole("button", { name: "Approve and send" }));
  expect(fetchMock).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Yes, send" }));

  await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  expect(sent()).toEqual({ path: "/api/drafts/d1/approve", body: { content_hash: HASH } });
});

test("a refused approval shows the reason", async () => {
  fetchMock.mockImplementation(async () =>
    Response.json({ detail: "the reply has changed since you opened it" }, { status: 409 }),
  );
  show("officer");

  await userEvent.click(screen.getByRole("button", { name: "Approve and send" }));
  await userEvent.click(screen.getByRole("button", { name: "Yes, send" }));

  expect((await screen.findByRole("alert")).textContent).toContain("The reply has changed");
});

test("rejecting needs a reason, and 'other' needs an explanation", async () => {
  show("officer");
  await userEvent.click(screen.getByRole("button", { name: "Reject" }));
  expect(button("Reject reply")?.disabled).toBe(true);

  await userEvent.selectOptions(screen.getByRole("combobox"), "other");
  await userEvent.type(screen.getByRole("textbox"), "too short");
  expect(button("Reject reply")?.disabled).toBe(true);

  await userEvent.type(screen.getByRole("textbox"), ", sorry");
  await userEvent.click(screen.getByRole("button", { name: "Reject reply" }));

  await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  expect(sent()).toEqual({
    path: "/api/drafts/d1/reject",
    body: { content_hash: HASH, reason: "other", comment: "too short, sorry" },
  });
});

test("a compliance manager sees no approve or reject button", () => {
  show("compliance_manager");

  expect(screen.queryAllByRole("button")).toEqual([]);
});

test("only a different senior approver gives the second approval", () => {
  const draft: Partial<DraftedReply> = {
    status: "awaiting_senior_approval",
    tier: 2,
    tier_triggers: ["high_value"],
  };
  show("officer", draft);
  expect(screen.queryAllByRole("button")).toEqual([]);
  cleanup();

  show("senior_approver", draft);
  expect(button("Approve and send")).not.toBeNull();
  cleanup();

  show("senior_approver", {
    ...draft,
    decisions: [
      {
        approver_id: "u1",
        approver_name: "Someone",
        decision: "approve",
        reason: null,
        comment: null,
        decided_at: "2026-10-20T06:20:00Z",
      },
    ],
  });
  expect(screen.queryAllByRole("button")).toEqual([]);
});

test("a reply whose payment changed says that it was not sent", () => {
  show("officer", { status: "superseded" });

  expect(screen.queryAllByRole("button")).toEqual([]);
  screen.getByText(/Not sent, because the payment changed/);
});
