import { Check, Info } from "lucide-react";

import { useApproveNotice } from "../../api/queries";
import type { ControlRoom } from "../../api/types";
import { canDecide, useSession } from "../../auth/session";
import { clock, dayAndTime } from "../../lib/format";
import { type Mood, type Step, tell } from "../../lib/incident";
import { BANKS } from "../../lib/routeMap";
import { Problem } from "../ui";

/** The crow that watches the map, and what it has to say. */
export function Crow({ room }: { room: ControlRoom }) {
  const { user } = useSession();
  const approve = useApproveNotice();
  const story = tell(room);
  const { notice } = story;
  return (
    <aside className={`card crow-panel ${story.mood}`} aria-label="Crow">
      <CrowHead mood={story.mood} bank={story.bank} />
      <div className="crow-says">
        <div role="status">
          <h2>{story.title}</h2>
          <p>{story.text}</p>
        </div>
        <dl>
          {story.numbers.map(({ value, name }) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <ol>
          {story.steps.map((step) => (
            <StepLine key={step.key} step={step} isPast={story.mood === "calm"} />
          ))}
        </ol>
        <Problem error={approve.error} />
        {notice && (
          <div className="crow-asks">
            <p>{notice.content}</p>
            {canDecide(user) ? (
              <>
                <button
                  className="button primary large"
                  disabled={approve.isPending || notice.recipients === 0}
                  onClick={() => approve.mutate(notice)}
                >
                  Approve for {notice.recipients}{" "}
                  {notice.recipients === 1 ? "customer" : "customers"}
                </button>
                {notice.kind === "delay" && (
                  <small>It also goes to customers who join the wait later.</small>
                )}
              </>
            ) : (
              <small>An officer has to approve this message.</small>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}

export function StepLine({ step, isPast = false }: { step: Step; isPast?: boolean }) {
  return (
    <li className={step.state}>
      <i aria-hidden="true">
        {step.state === "done" && <Check size={12} strokeWidth={3} />}
        {step.state === "fact" && <Info size={12} strokeWidth={2.5} />}
      </i>
      <span>{step.text}</span>
      {step.at && (
        <time dateTime={step.at}>
          {isPast ? dayAndTime(step.at).split(",")[0] : clock(step.at)}
        </time>
      )}
    </li>
  );
}

/** The same crow as on the sign-in page, turned to face what it watches. */
export function CrowHead({ mood, bank = null }: { mood: Mood; bank?: string | null }) {
  // The drawing is mirrored, so a positive x looks to the left, where the map is.
  const look = bank
    ? { transform: `translate(32px, ${-20 + BANKS.indexOf(bank) * 10}px)` }
    : undefined;
  return (
    <div className="crow-head" aria-hidden="true">
      <svg viewBox="-60 235 1300 560" preserveAspectRatio="xMidYMin slice">
        <g transform="translate(1250 0) scale(-1 1)">
          <path d="M-400 1100C-380 620 -120 270 250 262C560 256 760 440 760 700C760 860 700 980 600 1100Z" />
          <path d="M690 470C850 500 985 590 1064 712C950 756 830 770 722 772Z" />
          <path className="crow-beak" d="M742 664C850 664 960 684 1064 712" />
          <circle className="crow-iris" cx="520" cy="500" r="72" />
          <g className={look ? "crow-pupil" : "crow-pupil watching"} style={look}>
            <circle className={mood === "silent" ? "alarmed" : ""} cx="520" cy="500" r="36" />
            <circle className="crow-glint" cx="508" cy="486" r="10" />
          </g>
        </g>
      </svg>
    </div>
  );
}
