import { ShieldAlert, ShieldCheck } from "lucide-react";

import { useVerification } from "../api/queries";
import { clock } from "../lib/format";
import { Blocks } from "./Blocks";
import { Card, Problem } from "./ui";

export function ChainCheck() {
  const check = useVerification();
  const result = check.data;
  return (
    <Card title="Chain integrity">
      {check.isLoading && <Blocks height={68} />}
      {result && (
        <p className={result.is_valid ? "notice good" : "notice error"}>
          {result.is_valid ? <ShieldCheck size={18} /> : <ShieldAlert size={18} />}
          <span>
            <strong>
              {result.is_valid ? "Chain intact." : `Entry ${result.broken_seq} does not match.`}
            </strong>{" "}
            {result.entries_checked} entries checked at{" "}
            {clock(new Date(check.dataUpdatedAt).toISOString())}.
          </span>
        </p>
      )}
      <p>
        Each entry carries the hash of the one before it, so changing or removing one breaks the
        chain and shows up here.
      </p>
      <Problem error={check.error} />
      <button
        className="button primary"
        disabled={check.isFetching}
        onClick={() => void check.refetch()}
      >
        <ShieldCheck size={16} /> {check.isFetching ? "Checking…" : "Verify full chain"}
      </button>
    </Card>
  );
}
