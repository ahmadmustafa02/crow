import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";

import * as api from "../api/client";
import type { User } from "../api/types";
import { useIsActive } from "../lib/useIsActive";
import { SignIn } from "../pages/SignIn";
import { SessionContext } from "./session";

const IDLE_CHECK_MS = 60_000;

type State = { user: User | null; notice: string | null } | "loading";

/**
 * Shows the sign-in screen until someone is signed in. The address does not change, so after
 * an expired session people return to the screen they were on (FR-M1.4).
 */
export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>("loading");
  const queries = useQueryClient();
  // On these pages people look on, or hold the phone and not the mouse.
  const isWatching = ["/demo", "/control-room"].includes(useLocation().pathname);
  const isActive = useIsActive(isWatching ? 10 : 1);
  const user = state === "loading" ? null : state.user;

  const end = useCallback(
    (notice: string | null) => {
      queries.clear(); // The next person must not see this one's data.
      setState({ user: null, notice });
    },
    [queries],
  );

  useEffect(() => {
    api.whenSignedOut(() => end("Your session has ended. Sign in to continue."));
    api.refresh().then(
      (found) => setState({ user: found, notice: null }),
      (error: Error) => setState({ user: null, notice: error.message }),
    );
  }, [end]);

  // Nothing is loaded while the person is away, so ask now and then whether the session is
  // still open. Otherwise case details would stay on the screen after it has ended.
  useEffect(() => {
    if (user === null || isActive) return;
    const timer = setInterval(() => {
      api.refresh().then(
        (found) => found ?? end("You were signed out because you were away."),
        () => undefined, // Not reachable right now. Try again next time.
      );
    }, IDLE_CHECK_MS);
    return () => clearInterval(timer);
  }, [user, isActive, end]);

  const signOut = useCallback(async () => {
    await api.signOut();
    end(null);
  }, [end]);

  const session = useMemo(
    () => (user ? { user, isActive, signOut } : null),
    [user, isActive, signOut],
  );

  if (state === "loading") return null;
  if (session === null) {
    return (
      <SignIn
        notice={state.notice}
        onSignedIn={(signedIn) => setState({ user: signedIn, notice: null })}
      />
    );
  }
  return <SessionContext.Provider value={session}>{children}</SessionContext.Provider>;
}
