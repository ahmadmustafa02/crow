import { FileUp } from "lucide-react";
import { type DragEvent, useEffect, useMemo, useRef, useState } from "react";

import { useCheck, useCheckFile, useChecks, useDemoStatus } from "../api/queries";
import type { Check } from "../api/types";
import { canDecide, useSession } from "../auth/session";
import { Blocks } from "../components/Blocks";
import { Differences } from "../components/missing-money/Differences";
import { FileMaker } from "../components/missing-money/FileMaker";
import { PaymentField } from "../components/missing-money/PaymentField";
import { NoVerdict, Verdict } from "../components/missing-money/Verdict";
import { Problem } from "../components/ui";
import { dayAndTime, money, words } from "../lib/format";
import { SWEEP_MS, dayName, grouped, ranked } from "../lib/missingMoney";

export function MissingMoney() {
  const { user } = useSession();
  const demo = useDemoStatus();
  const checks = useChecks();
  const [chosen, setChosen] = useState<string | null>(null);
  const shown = chosen ?? checks.data?.[0]?.id ?? null;
  const { data: check, error } = useCheck(shown);
  const send = useCheckFile();
  const isSweeping = useSweep(send.data?.id);
  const [isOver, setIsOver] = useState(false);
  const mayCheck = canDecide(user);
  const isLoading = !check && !error && !checks.error && (checks.isLoading || shown !== null);

  const read = (file: File | undefined) => {
    if (!file || !mayCheck || send.isPending) return;
    send.mutate(file, { onSuccess: ({ id }) => setChosen(id) });
  };
  const drop = {
    onDragOver: (event: DragEvent) => {
      event.preventDefault();
      setIsOver(true);
    },
    onDragLeave: (event: DragEvent) => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsOver(false);
    },
    onDrop: (event: DragEvent) => {
      event.preventDefault();
      setIsOver(false);
      read(event.dataTransfer.files[0]);
    },
  };

  return (
    <main className={isOver ? "missing-money over" : "missing-money"} {...(mayCheck ? drop : {})}>
      <section className="card money-card">
        <header>
          <h1>Missing money</h1>
          {checks.data && checks.data.length > 1 && (
            <select
              aria-label="Check"
              value={shown ?? ""}
              onChange={(event) => setChosen(event.target.value)}
            >
              {checks.data.map((one) => (
                <option key={one.id} value={one.id}>
                  {words(one.rail)}, {dayName(one.day)}. Checked {dayAndTime(one.checked_at)}
                </option>
              ))}
            </select>
          )}
          {check && mayCheck && <ChooseFile label="Check another file" onFile={read} />}
        </header>
        <Problem error={send.error ?? error ?? checks.error} />
        {isLoading && <Blocks height={380} />}
        {check && <Result key={check.id} check={check} isFresh={send.data?.id === check.id} />}
        {!check && !isLoading && (
          <div className="drop-zone">
            <FileUp size={34} strokeWidth={1.5} />
            <h2>{send.isPending ? "Comparing every payment" : "Drop a settlement file here"}</h2>
            <p>The CSV file that 1LINK or Raast sends after each day.</p>
            {mayCheck && <ChooseFile label="Choose a file" onFile={read} isMain />}
          </div>
        )}
      </section>
      {check && !isSweeping ? (
        <Verdict key={check.id} check={check} />
      ) : (
        <NoVerdict isChecking={send.isPending || isSweeping} />
      )}
      {mayCheck && demo.data?.is_enabled && <FileMaker />}
    </main>
  );
}

/** True for as long as the field shows a new comparison, so that the crow speaks after it. */
function useSweep(id: string | undefined): boolean {
  const [finished, setFinished] = useState<string | undefined>();
  useEffect(() => {
    if (!id) return;
    const timer = setTimeout(() => setFinished(id), SWEEP_MS);
    return () => clearTimeout(timer);
  }, [id]);
  return id !== undefined && id !== finished;
}

function Result({ check, isFresh }: { check: Check; isFresh: boolean }) {
  const [active, setActive] = useState<string | null>(null);
  const differences = useMemo(() => ranked(check), [check]);
  return (
    <>
      <p className="money-line">
        <strong>{money(check.amount)}</strong> sent over {words(check.rail)} on {dayName(check.day)}
        . {grouped(check.agreed)} of {grouped(check.payments)} payments agree.
      </p>
      <PaymentField
        check={check}
        differences={differences}
        active={active}
        isFresh={isFresh}
        onPoint={setActive}
      />
      {differences.length > 0 && (
        <div
          className={isFresh ? "differences-scroll fresh" : "differences-scroll"}
          tabIndex={0}
          role="region"
          aria-label="Differences"
        >
          <Differences
            check={check}
            differences={differences}
            active={active}
            onPoint={setActive}
          />
        </div>
      )}
    </>
  );
}

function ChooseFile({
  label,
  onFile,
  isMain = false,
}: {
  label: string;
  onFile: (file: File | undefined) => void;
  isMain?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        accept=".csv,text/csv"
        aria-label={label}
        hidden
        onChange={(event) => {
          onFile(event.target.files?.[0]);
          // The same file can then be chosen again, for example after a change.
          event.target.value = "";
        }}
      />
      <button
        className={isMain ? "button primary large" : "button"}
        onClick={() => input.current?.click()}
      >
        {label}
      </button>
    </>
  );
}
