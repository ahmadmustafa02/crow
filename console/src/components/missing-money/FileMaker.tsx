import { Download } from "lucide-react";
import { useMutation } from "@tanstack/react-query";

import { get } from "../../api/client";
import type { Rail, SettlementFileOut } from "../../api/types";
import { save } from "../../lib/files";
import { words } from "../../lib/format";
import { CLAIMED_RAILS } from "../../lib/missingMoney";
import { Problem } from "../ui";

/** The world outside Crow: the rails, which send a file after each day. */
export function FileMaker() {
  const download = useMutation({
    mutationFn: async (rail: Rail) => {
      const file = await get<SettlementFileOut>(`/demo/settlement-files/${rail}`);
      save(new Blob([file.content], { type: "text/csv" }), file.file_name);
    },
  });
  return (
    <section className="simulator" aria-label="Simulator">
      <div>
        <b>Simulator</b>
        <small>Crow is not told what is wrong</small>
      </div>
      {CLAIMED_RAILS.map((rail) => (
        <button
          key={rail}
          className="simulator-run"
          disabled={download.isPending}
          onClick={() => download.mutate(rail)}
        >
          <Download size={14} /> Get {words(rail)}’s file
        </button>
      ))}
      <span>
        A made-up file of the last full day, with mistakes in it. Change it in Excel if you like.
      </span>
      <Problem error={download.error} />
    </section>
  );
}
