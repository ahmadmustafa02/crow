import { useCaseAudit } from "../api/queries";
import type { DraftedReply } from "../api/types";
import { useSession } from "../auth/session";
import { ChainCheck } from "../components/ChainCheck";
import { Card, Pill, Problem, type Tone } from "../components/ui";
import { clock, words } from "../lib/format";
import { actionName } from "../lib/story";

const TONES: Record<string, Tone> = { agent: "purple", user: "blue" };

export function AuditTrail({ caseId, drafts }: { caseId: string; drafts: DraftedReply[] }) {
  const { user } = useSession();
  const audit = useCaseAudit(caseId);
  // The log names people by ID. These are the ones whose names this screen already has.
  const names = new Map([[user.id, user.name]]);
  for (const { approver_id, approver_name } of drafts.flatMap((draft) => draft.decisions)) {
    names.set(approver_id, approver_name);
  }

  return (
    <div className="columns main-and-side">
      <Card title="Every action on this case">
        <Problem error={audit.error} />
        <table>
          <thead>
            <tr>
              <th>Entry</th>
              <th>Time</th>
              <th>Who</th>
              <th>What happened</th>
              <th>Hash</th>
            </tr>
          </thead>
          <tbody>
            {audit.data?.map((entry) => {
              const [kind = "", id = ""] = entry.actor.split(":");
              return (
                <tr key={entry.seq}>
                  <td>#{entry.seq}</td>
                  <td>{clock(entry.occurred_at)}</td>
                  <td>
                    <Pill tone={TONES[kind] ?? "grey"}>
                      {kind === "user" ? (names.get(id) ?? "Staff member") : words(id)}
                    </Pill>
                  </td>
                  <td>
                    <b>{actionName(entry.action)}</b>
                  </td>
                  <td className="hash" title={`${entry.hash}\nafter ${entry.prev_hash}`}>
                    {entry.hash.slice(0, 16)}…
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Card>
      <ChainCheck />
    </div>
  );
}
