import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, FileText } from "lucide-react";

import { getFile } from "../api/client";
import { useCreatePack, usePacks } from "../api/queries";
import type { CaseSummary, EvidencePack as Pack } from "../api/types";
import { Card, Pill, Problem } from "../components/ui";
import { dayAndTime } from "../lib/format";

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
      <Card title="Packs made for this case">
        <Problem error={packs.error ?? download.error} />
        {packs.data?.length === 0 && <p className="muted">None yet.</p>}
        {packs.data?.map((pack) => (
          <div className="row" key={pack.id}>
            <span className="tile blue">
              <FileText size={17} />
            </span>
            <div>
              <b>{dayAndTime(pack.created_at)}</b>
              <small>Made by {pack.created_by_name}</small>
              <span className="hash">SHA-256 {pack.sha256}</span>
            </div>
            <Pill tone="yellow">{pack.is_signed ? "Signed" : "Not signed"}</Pill>
            <button
              className="button"
              disabled={download.isPending}
              onClick={() => download.mutate(pack)}
            >
              <Download size={15} /> Download
            </button>
          </div>
        ))}
      </Card>
      <Card title="New pack">
        <p>
          One PDF with the complaint, the payment timeline, the finding, every reply and decision,
          and the audit log as they are now.
        </p>
        <p>Account numbers, IBANs, phone numbers and CNICs are masked.</p>
        <p className="notice warning">This build does not sign packs digitally yet.</p>
        <Problem error={create.error} />
        <button
          className="button primary large"
          disabled={create.isPending}
          onClick={() => create.mutate()}
        >
          {create.isPending ? "Creating…" : "Create evidence pack"}
        </button>
      </Card>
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
