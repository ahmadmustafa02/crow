import { createContext, useContext } from "react";

import type { User } from "../api/types";

export interface Session {
  user: User;
  isActive: boolean;
  signOut: () => Promise<void>;
}

export const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (session === null) throw new Error("useSession needs a SessionProvider");
  return session;
}

// The API enforces these too. Here they only decide what is worth showing.
export function canDecide(user: User): boolean {
  return user.role === "officer" || user.role === "senior_approver";
}

export function canReadAnalytics(user: User): boolean {
  return user.role === "senior_approver" || user.role === "compliance_manager";
}

export function canReadCases(user: User): boolean {
  return user.role !== "administrator";
}

export function canPauseAgents(user: User): boolean {
  return user.role === "senior_approver" || user.role === "administrator";
}

export function canResumeAgents(user: User): boolean {
  return user.role === "administrator";
}
