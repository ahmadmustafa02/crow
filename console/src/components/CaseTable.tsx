import { Link, useNavigate } from "react-router-dom";

import type { CaseSummary } from "../api/types";
import { dayAndTime, money, words } from "../lib/format";
import { Band, Pill, type Tone } from "./ui";

const TONES: Partial<Record<CaseSummary["status"], Tone>> = {
  awaiting_senior_approval: "purple",
  awaiting_link_review: "blue",
  manual_handling: "yellow",
  resolved: "green",
  closed: "green",
};

export function CaseTable({ cases }: { cases: CaseSummary[] }) {
  const navigate = useNavigate();
  return (
    <div className="scroll">
      <table className="cases">
        <thead>
          <tr>
            <th>Case</th>
            <th>Customer</th>
            <th className="right">Amount</th>
            <th>Rail</th>
            <th>Diagnosis</th>
            <th>Tier</th>
            <th>Status</th>
            <th>Deadline</th>
          </tr>
        </thead>
        <tbody>
          {cases.map((item) => {
            const to = `/cases/${item.id}`;
            return (
              <tr key={item.id} onClick={() => navigate(to)}>
                <td>
                  <Link to={to} onClick={(event) => event.stopPropagation()}>
                    {item.reference}
                  </Link>
                </td>
                <td>{item.customer_reference}</td>
                <td className="right">{item.amount ? money(item.amount) : "–"}</td>
                <td>{item.rail ? words(item.rail) : "–"}</td>
                <td>{item.labels.map(words).join(", ") || "–"}</td>
                <td>{item.tier ? <Tier tier={item.tier} /> : "–"}</td>
                <td>
                  <Pill tone={TONES[item.status] ?? "grey"}>{words(item.status)}</Pill>
                </td>
                <td>
                  {item.closed_at ? `Closed ${dayAndTime(item.closed_at)}` : <Band item={item} />}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Tier({ tier }: { tier: number }) {
  return <span className={tier === 2 ? "tier two" : "tier"}>T{tier}</span>;
}
