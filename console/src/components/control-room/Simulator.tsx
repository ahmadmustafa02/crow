import { Play, Square } from "lucide-react";

import { useChangeTraffic, useTraffic } from "../../api/queries";
import type { Rail } from "../../api/types";
import { words } from "../../lib/format";
import { BANKS, RAILS } from "../../lib/routeMap";
import { Problem } from "../ui";

/** The world outside Crow: payments that are made up, and banks that can fall silent. */
export function Simulator() {
  const { data: traffic, error } = useTraffic();
  const change = useChangeTraffic();
  const { is_running: isRunning = false, silenced = [] } = traffic ?? {};
  const isSilenced = (rail: Rail, bank: string) =>
    silenced.some((route) => route.rail === rail && route.bank === bank);
  const toggle = (rail: Rail, bank: string) =>
    change.mutate({
      is_running: true,
      silenced: isSilenced(rail, bank)
        ? silenced.filter((route) => route.rail !== rail || route.bank !== bank)
        : [...silenced, { rail, bank }],
    });

  return (
    <section className="simulator" aria-label="Simulator">
      <div>
        <b>Simulator</b>
        <small>Crow cannot see these switches</small>
      </div>
      <button
        className="simulator-run"
        disabled={!traffic || change.isPending}
        onClick={() => change.mutate({ is_running: !isRunning, silenced: [] })}
      >
        {isRunning ? <Square size={13} /> : <Play size={13} />}
        {isRunning ? "Stop payments" : "Start payments"}
      </button>
      {isRunning ? (
        <div className="simulator-banks" role="group" aria-label="Stop a bank from answering">
          <span>Silence</span>
          {BANKS.map((bank) => (
            <span key={bank} className="simulator-bank">
              {words(bank).replace(/ Bank$|^Bank /, "")}
              {RAILS.map((rail) => (
                <button
                  key={rail}
                  aria-label={`${words(bank)} on ${words(rail)}`}
                  aria-pressed={isSilenced(rail, bank)}
                  disabled={change.isPending}
                  onClick={() => toggle(rail, bank)}
                >
                  {words(rail)}
                </button>
              ))}
            </span>
          ))}
        </div>
      ) : (
        <span>The payments are made up. They go through the real Crow, for up to 10 minutes.</span>
      )}
      <Problem error={change.error ?? error} />
    </section>
  );
}
