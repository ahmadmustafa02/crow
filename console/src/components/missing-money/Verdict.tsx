import { useApproveClaim } from "../../api/queries";
import type { Check } from "../../api/types";
import { canDecide, useSession } from "../../auth/session";
import { words } from "../../lib/format";
import { judge } from "../../lib/missingMoney";
import { CrowHead, StepLine } from "../control-room/Crow";
import { Problem } from "../ui";

/** What the crow makes of the file, and the claim it wrote. */
export function Verdict({ check }: { check: Check }) {
  const { user } = useSession();
  const approve = useApproveClaim();
  const { mood, title, text, numbers, steps, claim } = judge(check);
  return (
    <aside className={`card crow-panel ${mood}`} aria-label="Crow">
      <CrowHead mood={mood} />
      <div className="crow-says">
        <div role="status">
          <h2>{title}</h2>
          <p>{text}</p>
        </div>
        <dl>
          {numbers.map(({ value, name }) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <ol>
          {steps.map((step) => (
            <StepLine key={step.key} step={step} />
          ))}
        </ol>
        <Problem error={approve.error} />
        {claim && (
          <div className="crow-asks claim">
            <p tabIndex={0} aria-label="The claim">
              {claim}
            </p>
            {canDecide(user) ? (
              <button
                className="button primary large"
                disabled={approve.isPending}
                onClick={() => approve.mutate(check)}
              >
                Approve the claim to {words(check.rail)}
              </button>
            ) : (
              <small>An officer has to approve this claim.</small>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}

/** Before there is a file to speak about. */
export function NoVerdict({ isChecking }: { isChecking: boolean }) {
  return (
    <aside className="card crow-panel calm" aria-label="Crow">
      <CrowHead mood="calm" />
      <div className="crow-says">
        <div role="status">
          <h2>{isChecking ? "I am comparing them." : "Give me the rail’s file."}</h2>
          <p>
            Every day 1LINK and Raast say which payments they paid out. I compare each one with our
            own records and show only what does not match.
          </p>
        </div>
      </div>
    </aside>
  );
}
