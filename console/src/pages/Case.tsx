import { Link, Navigate, useParams } from "react-router-dom";

import { useCase, useCaseAudit, useDrafts, useSummary, useTimeline } from "../api/queries";
import { AuditTrail } from "../case/AuditTrail";
import { CaseHeader } from "../case/CaseHeader";
import { EvidencePack } from "../case/EvidencePack";
import { Investigation } from "../case/Investigation";
import { Reply } from "../case/Reply";
import { Timeline } from "../case/Timeline";
import { Blocks } from "../components/Blocks";
import { Problem } from "../components/ui";

const TABS = {
  timeline: "Timeline",
  investigation: "Investigation",
  reply: "Reply and approval",
  audit: "Audit trail",
  evidence: "Evidence",
};

export function Case() {
  const { caseId = "", tab = "timeline" } = useParams();
  const summary = useSummary(caseId);
  const detail = useCase(caseId);
  const timeline = useTimeline(caseId, detail.data?.payment_id);
  const drafts = useDrafts(caseId);
  const audit = useCaseAudit(caseId);

  if (!(tab in TABS)) return <Navigate to={`/cases/${caseId}`} replace />;
  const error = summary.error ?? detail.error ?? timeline.error ?? drafts.error;
  if (
    audit.isLoading ||
    !summary.data ||
    !detail.data ||
    !drafts.data ||
    (detail.data.payment_id && !timeline.data)
  ) {
    return (
      <main>
        {error ? (
          <Problem error={error} />
        ) : (
          <>
            <Blocks height={202} />
            <Blocks height={40} />
            <div className="columns main-and-side">
              <Blocks count={2} height={486} />
            </div>
          </>
        )}
      </main>
    );
  }
  return (
    <main>
      <CaseHeader summary={summary.data} />
      <nav className="tabs" aria-label="Case">
        {Object.entries(TABS).map(([path, name]) => (
          <Link
            key={path}
            to={`/cases/${caseId}/${path}`}
            className="tab"
            aria-current={path === tab ? "page" : undefined}
          >
            {name} {path === "audit" && audit.data && <small>{audit.data.length}</small>}
          </Link>
        ))}
      </nav>
      <Problem error={error} />
      {tab === "timeline" && <Timeline detail={detail.data} timeline={timeline.data} />}
      {tab === "investigation" && (
        <Investigation detail={detail.data} timeline={timeline.data} drafts={drafts.data} />
      )}
      {tab === "reply" && (
        <Reply summary={summary.data} timeline={timeline.data} drafts={drafts.data} />
      )}
      {tab === "audit" && <AuditTrail caseId={caseId} drafts={drafts.data} />}
      {tab === "evidence" && <EvidencePack summary={summary.data} />}
    </main>
  );
}
