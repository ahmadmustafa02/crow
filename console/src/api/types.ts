import type { components } from "./schema";

type Schemas = components["schemas"];

export type AccessToken = Schemas["AccessToken"];
export type AgentStatus = Schemas["AgentStatus"];
export type Analytics = Schemas["Analytics"];
export type User = Schemas["CurrentUser"];
export type CaseSummary = Schemas["CaseSummary"];
export type CaseDetail = Schemas["CaseDetail"];
export type PaymentTimeline = Schemas["PaymentTimeline"];
export type TimelineStep = Schemas["TimelineStep"];
export type Baseline = Schemas["BaselineDiagnosis"];
export type DraftedReply = Schemas["DraftedReply"];
export type AuditRecord = Schemas["AuditRecord"];
export type AuditVerification = Schemas["AuditVerification"];
export type EvidencePack = Schemas["EvidencePack"];
export type DemoStatus = Schemas["DemoStatus"];
export type DemoPayment = Schemas["DemoPayment"];
export type DemoPaymentIn = Schemas["DemoPaymentIn"];
export type DemoComplaintIn = Schemas["DemoComplaintIn"];
export type OpenedCase = Schemas["Case"];
export type SlaBand = Schemas["SlaBand"];
export type DiagnosisLabel = Schemas["DiagnosisLabel"];
export type RejectionReason = Schemas["RejectionReason"];
