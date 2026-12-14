import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { canDecide, canReadCases, useSession } from "../auth/session";
import { get, post } from "./client";
import type {
  AgentStatus,
  Analytics,
  AuditRecord,
  AuditVerification,
  Baseline,
  CaseDetail,
  CaseSummary,
  DemoComplaintIn,
  DemoPayment,
  DemoPaymentIn,
  DemoStatus,
  DraftedReply,
  EvidencePack,
  OpenedCase,
  PaymentTimeline,
  RejectionReason,
} from "./types";

// FR-B10.1 asks for changes within 2 seconds.
const REFRESH_MS = 2_000;
const ANALYTICS_REFRESH_MS = 10_000;

function useLive<T>(key: readonly string[], path: string, isEnabled = true) {
  const { isActive } = useSession();
  return useQuery({
    queryKey: key,
    queryFn: () => get<T>(path),
    enabled: isEnabled,
    refetchInterval: isActive ? REFRESH_MS : false,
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

export const useMakePayment = () =>
  useMutation({ mutationFn: (body: DemoPaymentIn) => post<DemoPayment>("/demo/payments", body) });

export const useSendComplaint = () =>
  useMutation({
    mutationFn: (body: DemoComplaintIn) => post<OpenedCase>("/demo/complaints", body),
  });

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
