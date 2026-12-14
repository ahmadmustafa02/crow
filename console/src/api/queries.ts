import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { canDecide, canReadCases, useSession } from "../auth/session";
import { get, post, put } from "./client";
import type {
  AgentStatus,
  Analytics,
  AuditRecord,
  AuditVerification,
  Baseline,
  CaseDetail,
  CaseSummary,
  Check,
  CheckSummary,
  ControlRoom,
  DemoChat,
  DemoPaymentIn,
  DemoPhone,
  DemoStatus,
  DraftedReply,
  EvidencePack,
  Notice,
  PaymentTimeline,
  RejectionReason,
  TrafficChange,
  TrafficStatus,
} from "./types";

// FR-B10.1 asks for changes within 2 seconds.
const REFRESH_MS = 2_000;
// Payments are drawn while they move, which needs news more often.
const CONTROL_ROOM_REFRESH_MS = 1_000;
const ANALYTICS_REFRESH_MS = 10_000;

function useLive<T>(
  key: readonly string[],
  path: string,
  isEnabled = true,
  refreshMs = REFRESH_MS,
) {
  const { isActive } = useSession();
  return useQuery({
    queryKey: key,
    queryFn: () => get<T>(path),
    enabled: isEnabled,
    refetchInterval: isActive ? refreshMs : false,
    refetchOnWindowFocus: false,
  });
}

export function useCases(show: "open" | "finished") {
  const { user } = useSession();
  return useLive<CaseSummary[]>(["cases", show], `/cases?show=${show}`, canReadCases(user));
}

export const useSummary = (caseId: string) =>
  useLive<CaseSummary>(["case", caseId, "summary"], `/cases/${caseId}/summary`);

export const useCase = (caseId: string) =>
  useLive<CaseDetail>(["case", caseId, "detail"], `/cases/${caseId}`);

export const useTimeline = (caseId: string, paymentId: string | null | undefined) =>
  useLive<PaymentTimeline>(
    ["case", caseId, "timeline", paymentId ?? ""],
    `/payments/${paymentId}/timeline`,
    Boolean(paymentId),
  );

export const useDrafts = (caseId: string) =>
  useLive<DraftedReply[]>(["case", caseId, "drafts"], `/cases/${caseId}/drafts`);

export const useCaseAudit = (caseId: string) =>
  useLive<AuditRecord[]>(["case", caseId, "audit"], `/cases/${caseId}/audit`);

export const usePacks = (caseId: string) =>
  useLive<EvidencePack[]>(["case", caseId, "packs"], `/cases/${caseId}/evidence-packs`);

export const useBaseline = (caseId: string, isLinked: boolean) =>
  useLive<Baseline>(["case", caseId, "baseline"], `/cases/${caseId}/baseline`, isLinked);

/** Counts every case of the period, so it is refreshed less often than a case is. */
export function useAnalytics(days: number) {
  const { isActive } = useSession();
  return useQuery({
    queryKey: ["analytics", days],
    queryFn: () => get<Analytics>(`/analytics?days=${days}`),
    refetchInterval: isActive ? ANALYTICS_REFRESH_MS : false,
    refetchOnWindowFocus: false,
    placeholderData: keepPreviousData,
  });
}

/** Checks every entry, so it runs when asked and not every two seconds. */
export const useVerification = () =>
  useQuery({
    queryKey: ["verification"],
    queryFn: () => get<AuditVerification>("/audit/verify"),
    refetchOnWindowFocus: false,
  });

/** Whether the agents are running, which every role may see. */
export const useAgents = () => useLive<AgentStatus>(["agents"], "/agents/status");

/** Stop or restart the agents (BR-29). The reason goes into the audit log. */
export function useSwitchAgents() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: ({ action, reason }: { action: "pause" | "resume"; reason: string }) =>
      post<AgentStatus>(`/agents/${action}`, { reason }),
    onSettled: () => queries.invalidateQueries({ queryKey: ["agents"] }),
  });
}

/** Whether this installation offers the live demo, to those who may use it. */
export function useDemoStatus() {
  const { user } = useSession();
  return useQuery({
    queryKey: ["demo"],
    queryFn: () => get<DemoStatus>("/demo"),
    enabled: canDecide(user),
    staleTime: Infinity,
  });
}

const phonePath = (code: string) => `/demo/phones/${code}`;

export const useAddPhone = () => useMutation({ mutationFn: () => post<DemoPhone>("/demo/phones") });

/** What has happened on the customer's phone. */
export const usePhone = (code: string) =>
  useLive<DemoPhone>(["demo", "phone", code], phonePath(code));

export function useStartRound(code: string) {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: () => post<DemoPhone>(`${phonePath(code)}/rounds`),
    onSuccess: (phone) => {
      queries.setQueryData(["demo", "phone", code], phone);
      return queries.invalidateQueries({ queryKey: ["demo", "chat", code] });
    },
  });
}

/** What the customer sees. Like everything the phone does, it needs the code and no sign-in. */
export const useChat = (code: string) =>
  useQuery({
    queryKey: ["demo", "chat", code],
    queryFn: () => get<DemoChat>(`${phonePath(code)}/chat`),
    refetchInterval: REFRESH_MS,
  });

export const usePay = (code: string) =>
  useFromPhone<DemoPaymentIn>(code, `${phonePath(code)}/payments`);

export const useComplain = (code: string) =>
  useFromPhone<{ text: string }>(code, `${phonePath(code)}/complaints`);

function useFromPhone<T>(code: string, path: string) {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (body: T) => post<DemoChat>(path, body),
    onSuccess: (chat) => {
      queries.setQueryData(["demo", "chat", code], chat);
      return queries.invalidateQueries({ queryKey: ["demo", "phone", code] });
    },
  });
}

export const useControlRoom = () =>
  useLive<ControlRoom>(["control-room"], "/control-room", true, CONTROL_ROOM_REFRESH_MS);

/** Approve a message to the customers of an incident, as it was on the screen (BR-28). */
export function useApproveNotice() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (notice: Notice) =>
      post<ControlRoom>(`/control-room/messages/${notice.id}/approve`, {
        content_hash: notice.content_hash,
      }),
    onSuccess: (room) => queries.setQueryData(["control-room"], room),
    onError: () => queries.invalidateQueries({ queryKey: ["control-room"] }),
  });
}

export const useChecks = () => useLive<CheckSummary[]>(["checks"], "/reconciliations");

export const useCheck = (id: string | null) =>
  useLive<Check>(["check", id ?? ""], `/reconciliations/${id}`, id !== null);

/** Compare a rail's settlement file with our own payments. */
export function useCheckFile() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) =>
      post<Check>("/reconciliations", { file_name: file.name, content: await file.text() }),
    onSuccess: (check) => {
      queries.setQueryData(["check", check.id], check);
      return queries.invalidateQueries({ queryKey: ["checks"] });
    },
  });
}

/** Send the claim to the rail, as it was on the screen (BR-28). */
export function useApproveClaim() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: ({ id, claim_hash }: Check) =>
      post<Check>(`/reconciliations/${id}/claim`, { claim_hash }),
    onSuccess: (check) => queries.setQueryData(["check", check.id], check),
    onError: (_error, { id }) => queries.invalidateQueries({ queryKey: ["check", id] }),
  });
}

export const useTraffic = () => useLive<TrafficStatus>(["demo", "traffic"], "/demo/traffic");

export function useChangeTraffic() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (change: TrafficChange) => put<TrafficStatus>("/demo/traffic", change),
    onSuccess: (traffic) => queries.setQueryData(["demo", "traffic"], traffic),
  });
}

export type Decision =
  { kind: "approve" } | { kind: "reject"; reason: RejectionReason; comment: string | null };

/** Decide on exactly the text that was on the screen, which its hash identifies (BR-28). */
export function useDecide(draft: DraftedReply) {
  const refresh = useRefreshCase(draft.case_id);
  return useMutation({
    mutationFn: ({ kind, ...details }: Decision) =>
      post<DraftedReply>(`/drafts/${draft.id}/${kind}`, {
        content_hash: draft.content_hash,
        ...details,
      }),
    onSettled: refresh,
  });
}

export function useCreatePack(caseId: string) {
  const refresh = useRefreshCase(caseId);
  return useMutation({
    mutationFn: () => post<EvidencePack>(`/cases/${caseId}/evidence-packs`),
    onSettled: refresh,
  });
}

function useRefreshCase(caseId: string) {
  const queries = useQueryClient();
  return () =>
    Promise.all([
      queries.invalidateQueries({ queryKey: ["case", caseId] }),
      queries.invalidateQueries({ queryKey: ["cases"] }),
    ]);
}
