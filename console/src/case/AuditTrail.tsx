import { Bot, Cpu, Lock } from "lucide-react";
import { useState } from "react";

import { useCaseAudit } from "../api/queries";
import type { DraftedReply } from "../api/types";
import { useSession } from "../auth/session";
import { ChainCheck } from "../components/ChainCheck";
import { Segments } from "../components/Segments";
import { Card, Pill, Problem, type Tone } from "../components/ui";
import { clock, initials, words } from "../lib/format";
import { actionName } from "../lib/story";

type Kind = "human" | "agent" | "system";
const KINDS: Record<Kind, { name: string; tone: Tone }> = {
  human: { name: "Human", tone: "blue" },
  agent: { name: "Agent", tone: "purple" },
  system: { name: "System", tone: "grey" },
};

export function AuditTrail({ caseId, drafts }: { caseId: string; drafts: DraftedReply[] }) {
  const { user } = useSession();
  const audit = useCaseAudit(caseId);
  const [shown, setShown] = useState<Kind | "all">("all");
  // The log names people by ID. These are the ones whose names this screen already has.
  const names = new Map([[user.id, user.name]]);
  for (const { approver_id, approver_name } of drafts.flatMap((draft) => draft.decisions)) {
    names.set(approver_id, approver_name);
  }
  const entries = (audit.data ?? [])
    .map((entry) => {
      const [prefix = "", id = ""] = entry.actor.split(":");
      const kind: Kind = prefix === "user" ? "human" : prefix === "agent" ? "agent" : "system";
      const name = kind === "human" ? (names.get(id) ?? "Staff member") : words(id || prefix);
      return { ...entry, kind, name };
    })
    .filter(({ kind }) => shown === "all" || kind === shown);

  return (
    <div className="columns main-and-side">
      <Card
        title="Audit entries"
        aside={
          <Segments
            label="Entries shown"
            value={shown}
            onChange={setShown}
            options={[
              { value: "all", name: "All" },
              { value: "human", name: "Human" },
              { value: "agent", name: "Agent" },
              { value: "system", name: "System" },
            ]}
          />
        }
      >
        <Problem error={audit.error} />
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Time</th>
                <th>Actor</th>
                <th>Type</th>
                <th>What happened</th>
                <th>Hash</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(({ seq, occurred_at, kind, name, action, hash, prev_hash }) => (
                <tr key={seq}>
                  <td className="muted">{seq}</td>
                  <td>{clock(occurred_at)}</td>
                  <td>
                    <span className="actor">
                      {kind === "human" && <span className="avatar">{initials(name)}</span>}
                      {kind === "agent" && (
                        <span className="tile purple">
                          <Bot size={14} />
                        </span>
                      )}
                      {kind === "system" && (
                        <span className="tile grey">
                          <Cpu size={14} />
                        </span>
                      )}
                      {name}
                    </span>
                  </td>
                  <td>
                    <Pill tone={KINDS[kind].tone}>{KINDS[kind].name}</Pill>
                  </td>
                  <td>
                    {actionName(action)}
                    <code>{action}</code>
                  </td>
                  <td className="hash" title={`${hash}\nafter ${prev_hash}`}>
                    {hash.slice(0, 8)}…
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {audit.data && entries.length === 0 && <p className="empty">No entry of this type.</p>}
      </Card>
      <div className="stack">
        <ChainCheck />
        <p className="notice plain">
          <Lock size={16} /> Crow never changes or deletes an audit entry, and the database refuses
          it too.
        </p>
      </div>
    </div>
  );
}
