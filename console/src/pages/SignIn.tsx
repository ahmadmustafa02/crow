import { ArrowLeftRight, Copy, Eye, EyeOff, Undo2 } from "lucide-react";
import { type FormEvent, useState } from "react";

import { signIn } from "../api/client";
import type { User } from "../api/types";
import { CrowMark } from "../components/CrowMark";

interface Props {
  notice: string | null;
  onSignedIn: (user: User) => void;
}

export function SignIn({ notice, onSignedIn }: Props) {
  const [isVisible, setIsVisible] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setIsBusy(true);
    setError(null);
    try {
      onSignedIn(await signIn(String(form.get("email")), String(form.get("password"))));
    } catch (problem) {
      setError((problem as Error).message);
      setIsBusy(false);
    }
  }

  return (
    <div className="sign-in">
      <main className="card sign-in-form">
        <div className="brand">
          <CrowMark size={30} /> Crow
        </div>
        <form onSubmit={submit}>
          <h1>Welcome back</h1>
          <p className="muted">Sign in to your Kestrel Pay workspace</p>
          {notice && !error && <p className="notice">{notice}</p>}
          <label>
            Work email
            <input name="email" type="email" autoComplete="username" required autoFocus />
          </label>
          <label>
            Password
            <span className="password">
              <input
                name="password"
                type={isVisible ? "text" : "password"}
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                aria-label={isVisible ? "Hide password" : "Show password"}
                onClick={() => setIsVisible(!isVisible)}
              >
                {isVisible ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </span>
          </label>
          {error && (
            <p className="notice error" role="alert">
              {error}
            </p>
          )}
          <button className="button primary large" disabled={isBusy}>
            {isBusy ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className="muted small">
          After 5 wrong passwords the account locks for 15 minutes. Every sign-in is recorded.
        </p>
      </main>
      <aside className="sign-in-story" aria-hidden="true">
        <h2>Every failed payment traced. Every reply approved by a person.</h2>
        <p>
          Crow follows a payment across your wallet, 1LINK and Raast, explains what went wrong and
          drafts the reply. You decide what gets sent.
        </p>
        <div className="bar critical" style={{ width: "100%" }}>
          <span className="bar-icon">
            <ArrowLeftRight size={17} />
          </span>
          <b>Stuck</b>
        </div>
        <div className="bar at_risk" style={{ width: "82%" }}>
          <span className="bar-icon">
            <Copy size={17} />
          </span>
          <b>Duplicate</b>
        </div>
        <div className="bar normal" style={{ width: "64%" }}>
          <span className="bar-icon">
            <Undo2 size={17} />
          </span>
          <b>Reversed</b>
        </div>
      </aside>
    </div>
  );
}
