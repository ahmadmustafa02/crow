import {
  ArrowRight,
  Check,
  Hourglass,
  LoaderCircle,
  RotateCcw,
  Send,
  UserRound,
} from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";

import {
  useCaseAudit,
  useDemoStatus,
  useDrafts,
  useMakePayment,
  useSendComplaint,
  useSummary,
} from "../api/queries";
import type { DemoPayment, DiagnosisLabel } from "../api/types";
import { Approval } from "../case/Approval";
import { Card, Problem } from "../components/ui";
import { BANKS, SUGGESTIONS, type Step, keep, kept, readFinding, stepsOf } from "../lib/demo";
import { clock, money, words } from "../lib/format";

const PROBLEMS: Record<DiagnosisLabel, string> = {
  stuck: "The bank never answers",
  reversed: "It fails and the money comes back",
  credited_late: "It arrives, but hours late",
  duplicate: "The customer is charged twice",
  no_fault: "Nothing: it arrives normally",
};

export function Demo() {
  const status = useDemoStatus();
  const [round, setRound] = useState(kept);

  function update(next: typeof round) {
    keep(next);
    setRound(next);
  }

  if (!status.data?.is_enabled) {
    return (
      <main className="card">
        <h1>Live demo</h1>
        {status.isPending ? (
          <p className="muted">Loading…</p>
        ) : (
          <p className="muted">The demo is switched off on this installation.</p>
        )}
        <Problem error={status.error} />
      </main>
    );
  }
  return (
    <main>
      <header className="demo-header">
        <div>
          <h1>Break a payment and watch Crow work it out</h1>
          <p className="muted">
            The payment and the phone are simulated. The finding, the reply, the checks and the
            approval are Crow itself.
          </p>
        </div>
        {round.payment && (
          <button className="button" onClick={() => update({})}>
            <RotateCcw size={15} /> Start again
          </button>
        )}
      </header>
      <div className="demo">
        {round.payment && round.problem ? (
          <MadePayment payment={round.payment} problem={round.problem} />
        ) : (
          <MakePayment onMade={(payment, problem) => update({ payment, problem })} />
        )}
        {/* A new round gets a new phone, so nothing typed carries over. */}
        <Phone
          key={round.payment?.payment_id ?? "new"}
          payment={round.payment}
          caseId={round.caseId}
          sentText={round.text}
          onSent={(caseId, text) => update({ ...round, caseId, text })}
        />
        {round.caseId && round.problem ? (
          <Progress caseId={round.caseId} problem={round.problem} />
        ) : (
          <Card title="3. Crow at work">
            <Steps steps={stepsOf(undefined, undefined)} />
          </Card>
        )}
      </div>
    </main>
  );
}

function MakePayment({
  onMade,
}: {
  onMade: (payment: DemoPayment, problem: DiagnosisLabel) => void;
}) {
  const make = useMakePayment();
  const [amount, setAmount] = useState("25000");
  const [bank, setBank] = useState<DemoPayment["bank"]>("HBL");
  const [problem, setProblem] = useState<DiagnosisLabel>("stuck");

  function submit(event: FormEvent) {
    event.preventDefault();
    make.mutate({ amount, bank, problem }, { onSuccess: (payment) => onMade(payment, problem) });
  }

  return (
    <Card title="1. Make a payment">
      <form className="stack" onSubmit={submit}>
        <label>
          Amount in rupees
          <input
            type="number"
            required
            min={1}
            max={1000000}
            step={1}
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
        </label>
        <label>
          To a bank account at
          <select
            value={bank}
            onChange={(event) => setBank(event.target.value as DemoPayment["bank"])}
          >
            {BANKS.map((code) => (
              <option key={code} value={code}>
                {words(code)}
              </option>
            ))}
          </select>
        </label>
        <fieldset className="choices">
          <legend>What goes wrong?</legend>
          {Object.entries(PROBLEMS).map(([label, description]) => (
            <label key={label} className={label === problem ? "choice chosen" : "choice"}>
              <input
                type="radio"
                name="problem"
                checked={label === problem}
                onChange={() => setProblem(label as DiagnosisLabel)}
              />
              {description}
            </label>
          ))}
        </fieldset>
        <Problem error={make.error} />
        <button className="button primary large" disabled={make.isPending}>
          Send the payment <ArrowRight size={16} />
        </button>
        <p className="muted small">Your choice is not told to Crow. It sees only the records.</p>
      </form>
    </Card>
  );
}

function MadePayment({ payment, problem }: { payment: DemoPayment; problem: DiagnosisLabel }) {
  return (
    <Card title="1. Make a payment">
      <p className="finding">{money(payment.amount)}</p>
      <dl className="details">
        <dt>From</dt>
        <dd>Kestrel wallet</dd>
        <dt>To</dt>
        <dd>{words(payment.bank)}</dd>
        <dt>Dated</dt>
        <dd>{clock(payment.paid_at)}</dd>
        <dt>Receipt</dt>
        <dd>{payment.reference}</dd>
        <dt>Records</dt>
        <dd>{payment.records}</dd>
        <dt>You chose</dt>
        <dd>{PROBLEMS[problem]}</dd>
      </dl>
      <p className="notice">
        The payment is dated back, so that the problem has had time to show. Crow waits 30 minutes
        before it calls a payment stuck.
      </p>
    </Card>
  );
}

function Phone({
  payment,
  caseId,
  sentText,
  onSent,
}: {
  payment: DemoPayment | undefined;
  caseId: string | undefined;
  sentText: string | undefined;
  onSent: (caseId: string, text: string) => void;
}) {
  const send = useSendComplaint();
  const [text, setText] = useState("");
  const isReady = payment !== undefined && caseId === undefined;

  function submit(event: FormEvent) {
    event.preventDefault();
    const message = text.trim();
    if (!payment || !message) return;
    send.mutate(
      { payment_id: payment.payment_id, text: message },
      { onSuccess: (opened) => onSent(opened.id, message) },
    );
  }

  return (
    <section className="handset" aria-label="The customer’s phone">
      <header>
        <span className="avatar">KP</span>
        <div>
          <b>Kestrel Pay support</b>
          <small>2. The customer writes here</small>
        </div>
      </header>
      <div className="chat">
        {payment ? (
          <p className="bubble">
            {money(payment.amount)} sent to {words(payment.bank)}.
            <small>Receipt {payment.reference}</small>
          </p>
        ) : (
          <p className="chat-note">Make a payment first.</p>
        )}
        {sentText && <p className="bubble mine">{sentText}</p>}
        {caseId && <ReceivedReply caseId={caseId} />}
        {isReady && (
          <div className="suggestions">
            {SUGGESTIONS.map((suggestion) => (
              <button key={suggestion} type="button" onClick={() => setText(suggestion)}>
                {suggestion}
              </button>
            ))}
          </div>
        )}
        <Problem error={send.error} />
      </div>
      <form onSubmit={submit}>
        <input
          aria-label="Complaint"
          placeholder={caseId ? "Sent" : "Write a complaint in any words"}
          maxLength={500}
          disabled={!isReady}
          value={caseId ? "" : text}
          onChange={(event) => setText(event.target.value)}
        />
        <button aria-label="Send complaint" disabled={!isReady || !text.trim() || send.isPending}>
          <Send size={17} />
        </button>
      </form>
    </section>
  );
}

function ReceivedReply({ caseId }: { caseId: string }) {
  const drafts = useDrafts(caseId);
  const sent = drafts.data?.find((draft) => draft.status === "sent");
  return sent ? (
    <p className="bubble arrives" role="status">
      {sent.content}
    </p>
  ) : null;
}

function Progress({ caseId, problem }: { caseId: string; problem: DiagnosisLabel }) {
  const audit = useCaseAudit(caseId);
  const drafts = useDrafts(caseId);
  const summary = useSummary(caseId);
  const draft = drafts.data?.[0];
  const finding = readFinding(audit.data);
  const isDecided = !draft || draft.status === "sent";
  const isRight = finding?.labels.includes(problem);

  return (
    <Card
      title="3. Crow at work"
      aside={
        <Link className="button" to={`/cases/${caseId}/investigation`}>
          {summary.data?.reference ?? "Open case"} <ArrowRight size={14} />
        </Link>
      }
    >
      <Problem error={audit.error ?? drafts.error ?? summary.error} />
      <div className={isDecided ? "" : "progress"}>
        <div className="stack">
          <Steps steps={stepsOf(audit.data, draft)} />
          {finding && (
            <div className={isRight ? "verdict" : "verdict wrong"}>
              <div>
                <small>You chose</small>
                <b>{words(problem)}</b>
              </div>
              <div>
                <small>Crow found</small>
                <b>{finding.labels.map(words).join(", ")}</b>
              </div>
              {isRight ? <Check aria-label="They match" /> : <span>Not the same</span>}
            </div>
          )}
        </div>
        {draft && !isDecided && summary.data && (
          <div className="stack">
            <div className="phone">
              <div className="message">{draft.content}</div>
            </div>
            <Approval key={draft.id} draft={draft} summary={summary.data} />
          </div>
        )}
      </div>
    </Card>
  );
}

function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="steps">
      {steps.map((step) => (
        <li key={step.name} className={step.state}>
          <span className="step-icon">
            {step.state === "done" && <Check size={15} />}
            {step.state === "working" && <LoaderCircle size={15} className="spin" />}
            {step.state === "person" && <UserRound size={15} />}
            {step.state === "later" && <Hourglass size={13} />}
          </span>
          <div>
            <b>{step.name}</b>
            {step.detail && <small>{step.detail}</small>}
          </div>
          {step.after !== null && <time>{step.after}</time>}
        </li>
      ))}
    </ol>
  );
}
