import { useParams } from "react-router-dom";

import { Customer } from "../components/demo/Customer";

/** What the customer's phone shows after it scans the code on the live demo page. */
export function Phone() {
  const { code = "" } = useParams();
  return (
    <main className="phone-page">
      <Customer code={code} />
    </main>
  );
}
