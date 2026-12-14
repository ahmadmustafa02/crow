import { Eye, EyeOff } from "lucide-react";
import { type FormEvent, useRef, useState } from "react";

import { signIn } from "../api/client";
import type { User } from "../api/types";
import { CrowMark } from "../components/CrowMark";
import { CaseStory } from "../components/sign-in/CaseStory";
import { Watcher } from "../components/sign-in/Watcher";
import { type Design, DESIGNS, loadDesign, saveDesign } from "../lib/signInDesign";

interface Props {
  notice: string | null;
  onSignedIn: (user: User) => void;
}

const WELCOME: Record<Design, { title: string; line: string }> = {
  watcher: { title: "Sign in", line: "Kestrel Pay complaint desk" },
  light: { title: "Welcome back", line: "Sign in to your Kestrel Pay workspace" },
};

export function SignIn({ notice, onSignedIn }: Props) {
  const [design, setDesign] = useState(loadDesign);
  const [isVisible, setIsVisible] = useState(false);
  const [isTypingPassword, setIsTypingPassword] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const password = useRef<HTMLInputElement>(null);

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

  function choose(chosen: Design) {
    setDesign(chosen);
    saveDesign(chosen);
  }

  return (
    <div className={`sign-in ${design}-design`}>
      <main className="sign-in-form">
        <div className="brand">
          <CrowMark size={34} /> Crow
        </div>
        <form onSubmit={submit}>
          <h1>{WELCOME[design].title}</h1>
          <p className="muted">{WELCOME[design].line}</p>
          {notice && !error && <p className="notice">{notice}</p>}
          <label>
            Work email
            <input name="email" type="email" autoComplete="username" required autoFocus />
          </label>
          <label>
            Password
            <span className="password">
              <input
                ref={password}
                name="password"
                type={isVisible ? "text" : "password"}
                autoComplete="current-password"
                required
                onFocus={() => setIsTypingPassword(true)}
                onBlur={() => setIsTypingPassword(false)}
              />
              <button
                type="button"
                aria-label={isVisible ? "Hide password" : "Show password"}
                onClick={() => {
                  setIsVisible(!isVisible);
                  password.current?.focus();
                }}
              >
                {isVisible ? <EyeOff size={20} /> : <Eye size={20} />}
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
      {design === "watcher" ? (
        <Watcher isEyeClosed={isTypingPassword && !isVisible} />
      ) : (
        <CaseStory />
      )}
      <div className="design-switch" role="group" aria-label="Page design">
        {(Object.keys(DESIGNS) as Design[]).map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={name === design}
            onClick={() => choose(name)}
          >
            {DESIGNS[name]}
          </button>
        ))}
      </div>
    </div>
  );
}
