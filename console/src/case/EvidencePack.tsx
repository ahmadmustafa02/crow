import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Download, EyeOff, FileDown, FileText, Plus } from "lucide-react";

import { getFile } from "../api/client";
import { useCreatePack, usePacks } from "../api/queries";
import type { CaseSummary, EvidencePack as Pack } from "../api/types";
import { Card, Pill, Problem } from "../components/ui";
import { dayAndTime } from "../lib/format";

const CONTENTS = [
  ["Complaint", "The words of the customer, when they came and by which channel"],
  ["Payment timeline", "Every record with its source and time"],
  ["Diagnosis and evidence", "The finding and the records it cites"],
  ["Drafts and approved text", "Every version of the reply"],
  ["Approvals", "Who decided, when and why"],
  ["Audit excerpt", "The entries of this case, as they are now"],
] as const;

const MASKED = ["Account numbers", "IBANs", "Phone numbers", "CNICs"];

export function EvidencePack({ summary }: { summary: CaseSummary }) {
  const packs = usePacks(summary.id);
  const create = useCreatePack(summary.id);
  const queries = useQueryClient();
  const download = useMutation({
    mutationFn: async (pack: Pack) =>
      save(await getFile(`/evidence-packs/${pack.id}`), `${summary.reference}-evidence.pdf`),
    onSuccess: () => queries.invalidateQueries({ queryKey: ["case", summary.id, "audit"] }),
  });

  return (
    <div className="columns main-and-side">
      <Card title="Pack contents">
        <ul className="contents">
          {CONTENTS.map(([name, text]) => (
            <li key={name}>
              <span>
                <Check size={13} />
              </span>
              <div>
                <b>{name}</b>
                <p>{text}</p>
              </div>
            </li>
          ))}
        </ul>
      </Card>
      <div className="stack">
        <Card
          title="Redaction"
          aside={
            <Pill tone="green">
              <EyeOff size={13} /> Always on
            </Pill>
          }
        >
          <dl className="masked">
            {MASKED.map((name) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>Masked</dd>
              </div>
            ))}
          </dl>
        </Card>
        <Card title="Evidence PDF" note="Not digitally signed yet">
          <Problem error={packs.error ?? create.error ?? download.error} />
          {packs.data?.length === 0 && <p className="muted">No pack has been made yet.</p>}
          {packs.data?.map((pack) => (
            <div className="pack" key={pack.id}>
              <FileText size={18} />
              <div>
                <p>
                  <strong>{dayAndTime(pack.created_at)}</strong> by {pack.created_by_name}
                </p>
                <code title={pack.sha256}>SHA-256 {pack.sha256.slice(0, 20)}…</code>
              </div>
              <button
                className="round"
                aria-label={`Download the pack of ${dayAndTime(pack.created_at)}`}
                title="Download"
                disabled={download.isPending}
                onClick={() => download.mutate(pack)}
              >
                <Download size={16} />
              </button>
            </div>
          ))}
          <button
            className="button primary large"
            disabled={create.isPending}
            onClick={() => create.mutate()}
          >
            {packs.data?.length ? <Plus size={16} /> : <FileDown size={16} />}
            {create.isPending ? "Creating…" : "Create evidence pack"}
          </button>
        </Card>
      </div>
    </div>
  );
}

function save(file: Blob, name: string): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}
