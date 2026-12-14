import { Check, Send } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";

import { ApiError } from "../../api/client";
import { useChat, useComplain, usePay } from "../../api/queries";
import type { DemoChat, DemoPayment, DiagnosisLabel } from "../../api/types";
import { BANKS, PROBLEMS, SUGGESTIONS } from "../../lib/demo";
import { money, words } from "../../lib/format";
import { Problem } from "../ui";

/** The customer's wallet app: pay, complain, and wait for the reply. */
export function Customer({ code }: { code: string }) {
  const chat = useChat(code);

  if (chat.error instanceof ApiError && chat.error.status === 404) {
    return (
      <Wallet note="Live demo">
        <div className="ended">
          <h1>This code has ended</h1>
          <p>Scan the new code on the laptop.</p>
        </div>
      </Wallet>
    );
  }
  if (!chat.data) {
    return (
      <Wallet note="Live demo">
        <div className="ended">{chat.error ? <Problem error={chat.error} /> : "Connecting…"}</div>
      </Wallet>
    );
  }
  return chat.data.payment ? (
    <Support code={code} chat={chat.data} payment={chat.data.payment} />
  ) : (
    <SendMoney code={code} />
  );
}

function Wallet({ note, children }: { note: string; children: ReactNode }) {
  return (
    <div className="customer">
      <header>
        <span className="wallet-mark" aria-hidden="true">
          K
        </span>
        <div>
          <b>Kestrel Pay</b>
          <small>{note}</small>
        </div>
      </header>
      {children}
    </div>
  );
}

function SendMoney({ code }: { code: string }) {
  const pay = usePay(code);
  const [amount, setAmount] = useState("25000");
  const [bank, setBank] = useState<DemoPayment["bank"]>("HBL");
  const [problem, setProblem] = useState<DiagnosisLabel>("stuck");

  function submit(event: FormEvent) {
    event.preventDefault();
    pay.mutate({ amount, bank, problem });
  }

  return (
    <Wallet note="Send money">
      <form className="pay" onSubmit={submit}>
        <div className="fields">
          <label className="amount">
            Amount
            <span>
              PKR
              <input
                type="number"
                inputMode="numeric"
                required
                min={1}
                max={1000000}
                step={1}
                value={amount}
                onChange={(event) => setAmount(event.target.value)}
              />
            </span>
          </label>
          <fieldset className="banks">
            <legend>To an account at</legend>
            {BANKS.map((name) => (
              <label key={name} className="option">
                <input
                  type="radio"
                  name="bank"
                  checked={name === bank}
                  onChange={() => setBank(name)}
                />
                {words(name)}
              </label>
            ))}
          </fieldset>
          <fieldset>
            <legend>For the demo only: what should go wrong? Crow is not told.</legend>
            {Object.entries(PROBLEMS).map(([label, description]) => (
              <label key={label} className="option">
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
        </div>
        <Problem error={pay.error} />
        <button className="main-button" disabled={pay.isPending}>
          {pay.isPending ? "Sending…" : "Send money"}
        </button>
      </form>
    </Wallet>
  );
}

function Support({ code, chat, payment }: { code: string; chat: DemoChat; payment: DemoPayment }) {
  const complain = useComplain(code);
  const [text, setText] = useState("");
  const message = text.trim();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (message) complain.mutate({ text: message });
  }

  return (
    <Wallet note="Customer support">
      <div className="chat">
        <div className="receipt">
          <Check size={40} aria-hidden="true" />
          <span>Sent to {words(payment.bank)}</span>
          <strong>{money(payment.amount)}</strong>
          <small>Receipt {payment.reference}</small>
        </div>
        {chat.text && <p className="bubble mine">{chat.text}</p>}
        {chat.text && !chat.reply && (
          <p className="waiting">Complaint received. We are checking your payment.</p>
        )}
        {chat.reply && (
          <p className="bubble arrives" role="status">
            {chat.reply}
          </p>
        )}
        {!chat.text && (
          <div className="suggestions">
            {SUGGESTIONS.map((suggestion) => (
              <button key={suggestion} type="button" onClick={() => setText(suggestion)}>
                {suggestion}
              </button>
            ))}
          </div>
        )}
        <Problem error={complain.error} />
      </div>
      {!chat.text && (
        <form className="write" onSubmit={submit}>
          <input
            aria-label="Complaint"
            placeholder="Write in any words"
            maxLength={500}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <button aria-label="Send complaint" disabled={!message || complain.isPending}>
            <Send size={19} />
          </button>
        </form>
      )}
    </Wallet>
  );
}
