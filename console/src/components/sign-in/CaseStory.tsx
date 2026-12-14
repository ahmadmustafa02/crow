import { Check } from "lucide-react";
import { type CSSProperties, useEffect, useState } from "react";

interface Step {
  system: string;
  text: string;
  at: string;
  /** Where the bar starts and how wide it is, in percent of the track. */
  start: number;
  width: number;
  isCause?: boolean;
}

interface Story {
  cause: string;
  meaning: string;
  color: string;
  ink: string;
  customer: string;
  initials: string;
  complaint: string;
  steps: Step[];
  reply: string;
}

// Made-up examples. The page is shown before anyone has signed in, so it holds no real case.
const STORIES: Story[] = [
  {
    cause: "Stuck",
    meaning: "The bank never confirmed it",
    color: "#e5262e",
    ink: "#fff",
    customer: "Ayesha K.",
    initials: "AK",
    complaint: "I sent Rs 12,500 and it never arrived.",
    steps: [
      { system: "Wallet", text: "Rs 12,500 taken", at: "21:14:06", start: 0, width: 36 },
      { system: "1LINK", text: "Transfer accepted", at: "21:14:08", start: 25, width: 40 },
      {
        system: "Bank",
        text: "No confirmation",
        at: "Missing",
        start: 58,
        width: 42,
        isCause: true,
      },
    ],
    reply:
      "Your Rs 12,500 left your wallet, but the receiving bank has not confirmed it. We are following up with the bank and will update you.",
  },
  {
    cause: "Duplicate",
    meaning: "The customer paid twice",
    color: "#ffc933",
    ink: "#121826",
    customer: "Bilal R.",
    initials: "BR",
    complaint: "I paid once. Why was I charged twice?",
    steps: [
      { system: "Wallet", text: "Rs 4,200 taken", at: "13:02:41", start: 0, width: 38 },
      {
        system: "Wallet",
        text: "Rs 4,200 taken again",
        at: "13:02:49",
        start: 40,
        width: 44,
        isCause: true,
      },
      { system: "Raast", text: "Delivered once", at: "13:02:51", start: 62, width: 38 },
    ],
    reply:
      "You were charged twice for one payment, and only one was delivered. We are reviewing the second Rs 4,200 charge now.",
  },
  {
    cause: "Reversed",
    meaning: "The money came back",
    color: "#0e8a48",
    ink: "#fff",
    customer: "Hina S.",
    initials: "HS",
    complaint: "My transfer failed. Where is my money?",
    steps: [
      { system: "Wallet", text: "Rs 8,000 taken", at: "09:30:12", start: 0, width: 36 },
      { system: "Raast", text: "Transfer rejected", at: "09:30:15", start: 25, width: 38 },
      {
        system: "Wallet",
        text: "Rs 8,000 returned",
        at: "09:31:02",
        start: 58,
        width: 42,
        isCause: true,
      },
    ],
    reply:
      "Your transfer was rejected, so the full Rs 8,000 went back to your wallet at 09:31. You can try sending it again.",
  },
];

// When each part of a story appears, after the complaint itself.
const PHASES = [
  ["traced", 500],
  ["diagnosed", 2200],
  ["drafted", 3000],
  ["reaching", 5400],
  ["approved", 6700],
] as const;
const STORY_MS = 10_000;

const prefersStill = () =>
  typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** One complaint at a time, from the customer's message to the approved reply. */
export function CaseStory() {
  const [isStill] = useState(prefersStill);
  // Choosing the story that is already showing starts it again.
  const [showing, setShowing] = useState({ index: 0, run: 0 });
  const story = STORIES[showing.index];
  const show = (index: number) => setShowing(({ run }) => ({ index, run: run + 1 }));

  useEffect(() => {
    if (isStill) return;
    const next = (showing.index + 1) % STORIES.length;
    const timer = setTimeout(() => setShowing({ index: next, run: showing.run + 1 }), STORY_MS);
    return () => clearTimeout(timer);
  }, [showing, isStill]);

  return (
    <aside className="story">
      <svg className="story-bird" viewBox="2 5 30 22" aria-hidden="true">
        <circle cx="13" cy="16" r="10" />
        <path d="M20.5 11.2 31 16l-10.5 4.8z" />
      </svg>
      <h2>
        <span>Every failed payment traced.</span>
        <span>Every reply approved by a person.</span>
      </h2>
      {story && <Scene key={showing.run} story={story} isStill={isStill} />}
      <div className="story-tabs" role="group" aria-label="Example cases">
        {STORIES.map(({ cause, meaning }, index) => (
          <button
            key={cause}
            type="button"
            aria-pressed={index === showing.index}
            onClick={() => show(index)}
          >
            <b>{cause}</b>
            {meaning}
            <i
              key={index === showing.index ? showing.run : "idle"}
              style={{ animationDuration: `${STORY_MS}ms` }}
            />
          </button>
        ))}
      </div>
    </aside>
  );
}

function Scene({ story, isStill }: { story: Story; isStill: boolean }) {
  const [reached, setReached] = useState(isStill ? 3 : 0);

  useEffect(() => {
    if (isStill) return;
    const timers = PHASES.map(([, delay], index) => setTimeout(() => setReached(index + 1), delay));
    return () => timers.forEach(clearTimeout);
  }, [isStill]);

  const phases = PHASES.slice(0, reached).map(([name]) => name);
  return (
    <div
      className={["story-scene", ...phases].join(" ")}
      style={{ "--cause": story.color, "--on-cause": story.ink } as CSSProperties}
      aria-hidden="true"
    >
      <div className="story-case">
        <div className="story-complaint">
          <span className="story-face">{story.initials}</span>
          <p>
            {story.customer}
            <b>{story.complaint}</b>
          </p>
          <span className="story-cause">{story.cause}</span>
        </div>
        <div className="story-lanes">
          {story.steps.map((step) => (
            <div key={step.at} className="story-lane">
              <span>{step.system}</span>
              <div
                className={step.isCause ? "story-step is-cause" : "story-step"}
                style={{ left: `${step.start}%`, width: `${step.width}%` }}
              >
                {step.text}
                <em>{step.at}</em>
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="story-reply">
        <h3>Drafted reply</h3>
        <p>{story.reply}</p>
        <div className="story-foot">
          <span>Nothing is sent without you</span>
          <div className="story-approve">
            <span>Approve and send</span>
            <span>
              <Check size={18} strokeWidth={2.4} /> Approved
            </span>
          </div>
        </div>
        <svg className="story-hand" viewBox="0 0 24 24">
          <path d="M5 2.5 19.5 13l-6.6 1.1L9.4 20z" />
        </svg>
      </div>
    </div>
  );
}
