import { Link } from "react-router-dom";

import type { Check, FileDifference } from "../../api/types";
import { clock, money, words } from "../../lib/format";
import { explain, isOff } from "../../lib/missingMoney";

// A wrong file can differ everywhere. The claim still has all of them.
const SHOWN = 200;

const amount = (value: string | null) => (value === null ? "Nothing" : money(value));

/** The payments that do not agree, with what each side says. */
export function Differences({
  check,
  differences,
  active,
  onPoint,
}: {
  check: Check;
  differences: FileDifference[];
  active: string | null;
  onPoint: (id: string | null) => void;
}) {
  return (
    <table className="differences">
      <thead>
        <tr>
          <th scope="col">Payment</th>
          <th scope="col">What is wrong</th>
          <th scope="col">Our records</th>
          <th scope="col">{words(check.rail)}’s file</th>
        </tr>
      </thead>
      <tbody>
        {differences.slice(0, SHOWN).map((one, index) => (
          <tr
            key={one.id}
            className={active === one.id ? "active" : ""}
            onMouseEnter={() => onPoint(one.id)}
            onMouseLeave={() => onPoint(null)}
          >
            <td>
              <div className="payment">
                <i className={isOff(one) ? "number" : "number good"}>{index + 1}</i>
                <span>
                  <b>{words(one.bank)}</b>
                  <small>
                    {one.reference}, {clock(one.sent_at).slice(0, 5)}
                  </small>
                </span>
              </div>
            </td>
            <td>
              {explain(one.kind, check.rail)}
              {one.case_id && (
                <Link className="link" to={`/cases/${one.case_id}`}>
                  Customer’s case
                </Link>
              )}
            </td>
            <td className={one.our_amount === null ? "none" : ""}>{amount(one.our_amount)}</td>
            <td className={one.file_amount === null ? "none" : ""}>
              {one.kind === "paid_twice" && "2 × "}
              {amount(one.file_amount)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
