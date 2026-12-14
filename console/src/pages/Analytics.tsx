import { useState } from "react";
import type { ReactNode } from "react";

import { useAnalytics } from "../api/queries";
import type { Analytics as Figures } from "../api/types";
import { Blocks } from "../components/Blocks";
import { Segments } from "../components/Segments";
import { Card, PageHeader, Problem } from "../components/ui";
import { elapsed, words } from "../lib/format";

const PERIODS = [
  { value: 7, name: "7 days" },
  { value: 30, name: "30 days" },
  { value: 90, name: "90 days" },
  { value: 365, name: "Year" },
];

type Stage = Figures["stages"][number];
const STAGE_NAMES: Record<Stage["stage"], string> = {
  finding: "Finding",
  draft: "Drafted reply",
  approval: "Approval",
  resolution: "Resolution",
};

/** What went wrong, on which rails, and how long cases took. */
export function Analytics() {
  const [days, setDays] = useState(30);
  const { data, error, isLoading, isPlaceholderData } = useAnalytics(days);
  return (
    <main>
      <PageHeader
        title="Analytics"
        aside={<Segments label="Period" value={days} onChange={setDays} options={PERIODS} />}
      >
        {data ? summarise(data.cases) : "Where failures come from and how fast they are resolved."}
      </PageHeader>
      <Problem error={error} />
      {isLoading && (
        <div className="stack">
          <div className="columns halves">
            <Blocks count={2} height={362} />
          </div>
          <Blocks height={322} />
        </div>
      )}
      {data && (
        <div className={isPlaceholderData ? "stack updating" : "stack"}>
          <div className="columns halves">
            <Failures figures={data} />
            <Rails rails={data.rails} />
          </div>
          <Times stages={data.stages} />
        </div>
      )}
    </main>
  );
}

function Failures({ figures: { cases, failures } }: { figures: Figures }) {
  const most = largest(failures.map((item) => item.cases));
  return (
    <Card title="Failure types" note={`${cases.diagnosed} diagnosed cases`}>
      <Chart columns={["Finding", null, "Cases", "Share"]}>
        {failures.map((item) => (
          <tr key={item.label}>
            <th scope="row">{words(item.label)}</th>
            <Bar share={item.cases / most} colour={item.label} />
            <td>{item.cases}</td>
            <td>{percent(item.cases, cases.diagnosed)}</td>
          </tr>
        ))}
      </Chart>
      <p className="muted small">
        Share of the cases with a finding. A case with two findings counts in both.
      </p>
    </Card>
  );
}

function Rails({ rails }: { rails: Figures["rails"] }) {
  const most = largest(rails.map((item) => item.cases));
  return (
    <Card title="Rail performance" note="Complaints, and payments stuck now">
      <Chart columns={["Rail", null, "Complaints", "Stuck now"]}>
        {rails.map((item) => (
          <tr key={item.rail}>
            <th scope="row">{words(item.rail)}</th>
            <Bar share={item.cases / most} colour={item.rail} />
            <td>{item.cases}</td>
            <td>
              {item.stuck_payments} of {item.payments}
            </td>
          </tr>
        ))}
      </Chart>
      <p className="muted small">
        Stuck now counts all payments of the period, with or without a complaint.
      </p>
    </Card>
  );
}

function Times({ stages }: { stages: Stage[] }) {
  const longest = largest(stages.map((item) => item.p90_seconds ?? 0));
  return (
    <Card title="Time per case" note="From the complaint to each stage">
      <Chart
        columns={[
          "Until",
          null,
          <>
            <i className="swatch" />
            Median
          </>,
          <>
            <i className="swatch longer" />9 in 10 within
          </>,
          "Cases",
        ]}
      >
        {stages.map((item) => (
          <tr key={item.stage}>
            <th scope="row">{STAGE_NAMES[item.stage]}</th>
            <Bar
              colour="median"
              share={(item.median_seconds ?? 0) / longest}
              longer={(item.p90_seconds ?? 0) / longest}
            />
            <td>{time(item.median_seconds)}</td>
            <td>{time(item.p90_seconds)}</td>
            <td>{item.cases}</td>
          </tr>
        ))}
      </Chart>
      <p className="muted small">
        Nights and weekends are included. Cases that have not got that far are left out.
      </p>
    </Card>
  );
}

/** A column without a name holds the bars. The figures beside them say the same in text. */
function Chart({ columns, children }: { columns: ReactNode[]; children: ReactNode }) {
  return (
    <table className="chart">
      <thead>
        <tr>
          {columns.map((name, index) =>
            name === null ? (
              <td key={index} aria-hidden="true" />
            ) : (
              <th key={index} scope="col">
                {name}
              </th>
            ),
          )}
        </tr>
      </thead>
      <tbody>{children}</tbody>
    </table>
  );
}

function Bar({ share, longer = 0, colour }: { share: number; longer?: number; colour: string }) {
  return (
    <td aria-hidden="true" className="chart-cell">
      <div className={`chart-bar ${colour}`}>
        {longer > 0 && <span className="longer" style={{ width: `${longer * 100}%` }} />}
        {share > 0 && <span style={{ width: `${share * 100}%` }} />}
      </div>
    </td>
  );
}

function summarise({ received, linked, diagnosed }: Figures["cases"]): string {
  const complaints = received === 1 ? "1 case" : `${received} cases`;
  return `${complaints} received, ${linked} linked to a payment, ${diagnosed} with a finding`;
}

// At least 1, so that a chart without cases does not divide by zero.
const largest = (values: number[]) => Math.max(1, ...values);
const percent = (part: number, whole: number) =>
  whole === 0 ? "–" : `${Math.round((part / whole) * 100)}%`;
const time = (seconds: number | null) => (seconds === null ? "–" : elapsed(seconds));
