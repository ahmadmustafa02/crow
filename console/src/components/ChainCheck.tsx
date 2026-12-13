import { RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";

import { useVerification } from "../api/queries";
import { clock } from "../lib/format";
import { Problem } from "./ui";

export function ChainCheck() {
  const check = useVerification();
  const result = check.data;
  return (
    <section className="card">
      {result && (
        <div className="fact">
          <span className={`tile ${result.is_valid ? "green" : "red"}`}>
            {result.is_valid ? <ShieldCheck size={22} /> : <ShieldAlert size={22} />}
          </span>
          <div>
            <h2>
              {result.is_valid
                ? "Nothing has been changed"
                : `Entry ${result.broken_seq} does not match`}
            </h2>
            <p className="muted">
              {result.entries_checked} entries checked at{" "}
              {clock(new Date(check.dataUpdatedAt).toISOString())}
            </p>
          </div>
        </div>
      )}
      <p>
        Each entry of the audit log carries the hash of the one before it, so changing or removing
        one breaks the chain and shows up here.
      </p>
      <Problem error={check.error} />
      <button
        className="button wide"
        disabled={check.isFetching}
        onClick={() => void check.refetch()}
      >
        <RefreshCw size={15} /> {check.isFetching ? "Checking…" : "Check the whole log again"}
      </button>
    </section>
  );
}
