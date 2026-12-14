import { useCases } from "../api/queries";
import { useSession } from "../auth/session";
import { CaseTable } from "../components/CaseTable";
import { PageHeader, Problem } from "../components/ui";
import { inView } from "../lib/board";

export function ManualReview() {
  const { user } = useSession();
  const { data, error } = useCases("open");
  const cases = data?.filter((item) => inView(item, "person", user));
  return (
    <main>
      <PageHeader title="Manual review">
        Cases Crow would not decide by itself, because the cause or the payment was not clear.
      </PageHeader>
      <section className="card">
        <Problem error={error} />
        {cases?.length === 0 && <p className="empty">No case needs a person right now.</p>}
        {cases && cases.length > 0 && <CaseTable cases={cases} />}
      </section>
    </main>
  );
}

export function Finished() {
  const { data, error } = useCases("finished");
  return (
    <main>
      <PageHeader title="Finished cases">
        The latest first. Open one to see its reply, its approvals and its audit trail.
      </PageHeader>
      <section className="card">
        <Problem error={error} />
        {data?.length === 0 && <p className="empty">No case has been finished yet.</p>}
        {data && data.length > 0 && <CaseTable cases={data} />}
      </section>
    </main>
  );
}
