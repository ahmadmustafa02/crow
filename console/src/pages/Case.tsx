import { NavLink, Navigate, useParams } from "react-router-dom";

import { useCase, useDrafts, useSummary, useTimeline } from "../api/queries";
import { AuditTrail } from "../case/AuditTrail";
import { CaseHeader } from "../case/CaseHeader";
import { EvidencePack } from "../case/EvidencePack";
import { Investigation } from "../case/Investigation";
import { Reply } from "../case/Reply";
import { Timeline } from "../case/Timeline";
import { Problem } from "../components/ui";

const TABS = {
  timeline: "Timeline",
  investigation: "Investigation",
  reply: "Reply and approval",
  audit: "Audit trail",
  evidence: "Evidence pack",
};

export function Case() {
  const { caseId = "", tab = "timeline" } = useParams();
  const summary = useSummary(caseId);
  const detail = useCase(caseId);
  const timeline = useTimeline(caseId, detail.data?.payment_id);
  const drafts = useDrafts(caseId);

  if (!(tab in TABS)) return <Navigate to={`/cases/${caseId}`} replace />;
  const error = summary.error ?? detail.error ?? timeline.error ?? drafts.error;
  if (!summary.data || !detail.data || !drafts.data || (detail.data.payment_id && !timeline.data)) {
    return <main>{error ? <Problem error={error} /> : <p className="muted">Loading…</p>}</main>;
  }
  return (
    <main>
      <CaseHeader summary={summary.data} timeline={timeline.data} />
      <nav className="tabs" aria-label="Case">
        {Object.entries(TABS).map(([path, name]) => (
          <NavLink
            key={path}
            to={`/cases/${caseId}/${path}`}
            className={path === tab ? "active" : ""}
          >
            {name}
          </NavLink>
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
