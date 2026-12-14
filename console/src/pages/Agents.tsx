import { type FormEvent, useState } from "react";

import { useAgents, useSwitchAgents } from "../api/queries";
import type { AgentStatus } from "../api/types";
import { canResumeAgents, useSession } from "../auth/session";
import { Blocks } from "../components/Blocks";
import { ChainCheck } from "../components/ChainCheck";
import { PageHeader, Pill, Problem } from "../components/ui";
import { dayAndTime } from "../lib/format";

const SHORTEST_REASON = 3;

export function Agents() {
  const agents = useAgents();
  return (
    <main>
      <PageHeader title="Agent control">
        Stop the AI agents, and check that the audit log is intact. Every change is recorded.
      </PageHeader>
      <Problem error={agents.error} />
      {agents.isLoading && <Blocks height={92} />}
      {agents.data && <KillSwitch agents={agents.data} />}
      <ChainCheck />
    </main>
  );
}

function KillSwitch({ agents }: { agents: AgentStatus }) {
  const { user } = useSession();
  const change = useSwitchAgents();
  const [isAsking, setIsAsking] = useState(false);
  const [reason, setReason] = useState("");
  const isPaused = agents.is_paused;
  const isAllowed = !isPaused || canResumeAgents(user);

  function submit(event: FormEvent) {
    event.preventDefault();
    change.mutate(
      { action: isPaused ? "resume" : "pause", reason: reason.trim() },
      {
        onSuccess: () => {
          setIsAsking(false);
          setReason("");
        },
      },
    );
  }

  return (
    <section className={isPaused ? "card kill-switch paused" : "card kill-switch"}>
      <div className="kill-switch-top">
        <button
          className="switch"
          role="switch"
          aria-checked={isPaused}
          aria-label="Kill switch"
          disabled={!isAllowed}
          onClick={() => setIsAsking(!isAsking)}
        />
        <div>
          <h2>{isPaused ? "Agents are paused" : "Kill switch"}</h2>
          {isPaused ? (
            <p>
              {agents.changed_at && `Paused ${dayAndTime(agents.changed_at)}. `}
              {agents.reason && `Reason: ${agents.reason}. `}
              {!isAllowed && "Only an administrator can start them again."}
            </p>
          ) : (
            <p>
              Stops every agent run before its next step. Runs keep their progress. Senior approvers
              and administrators can pause; only an administrator can resume.
            </p>
          )}
        </div>
        <Pill tone={isPaused ? "red" : "green"}>{isPaused ? "Paused" : "Running"}</Pill>
      </div>
      {isAsking && isAllowed && (
        <form onSubmit={submit}>
          <label>
            {isPaused
              ? "Why are you starting the agents again?"
              : "Why are you pausing the agents?"}
            <input
              autoFocus
              maxLength={500}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </label>
          <button type="button" className="button" onClick={() => setIsAsking(false)}>
            Cancel
          </button>
          <button
            className="button primary"
            disabled={change.isPending || reason.trim().length < SHORTEST_REASON}
          >
            {isPaused ? "Resume agents" : "Pause agents"}
          </button>
        </form>
      )}
      <Problem error={change.error} />
    </section>
  );
}
