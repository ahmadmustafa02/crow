import { Copy, Laptop, RotateCcw, Smartphone } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useEffect, useState } from "react";

import { ApiError } from "../api/client";
import { useAddPhone, useDemoStatus, usePhone, useStartRound } from "../api/queries";
import type { DemoPhone } from "../api/types";
import { CrowAtRest, CrowAtWork } from "../components/demo/Crow";
import { Customer } from "../components/demo/Customer";
import { Card, PageHeader, Problem } from "../components/ui";
import { forgetCode, isOnlyHere, keepCode, keptCode } from "../lib/demo";
import { clock, money, words } from "../lib/format";

export function Demo() {
  const status = useDemoStatus();
  const [code, setCode] = useState(keptCode);

  if (!status.data?.is_enabled) {
    return (
      <main className="card">
        <h1>Live demo</h1>
        {status.isPending ? (
          <p className="muted">Loading…</p>
        ) : (
          <p className="muted">The demo is switched off on this installation.</p>
        )}
        <Problem error={status.error} />
      </main>
    );
  }
  return (
    <main>
      {code === null ? (
        <NewPhone
          onAdded={(added) => {
            keepCode(added);
            setCode(added);
          }}
        />
      ) : (
        <Round
          key={code}
          code={code}
          onEnded={() => {
            forgetCode();
            setCode(null);
          }}
        />
      )}
    </main>
  );
}

function NewPhone({ onAdded }: { onAdded: (code: string) => void }) {
  const { mutate, error } = useAddPhone();
  useEffect(() => mutate(undefined, { onSuccess: ({ code }) => onAdded(code) }), [mutate, onAdded]);
  return (
    <>
      <Heading />
      <Problem error={error} />
    </>
  );
}

function Heading({ onStartAgain }: { onStartAgain?: () => void }) {
  return (
    <PageHeader
      title="Live demo"
      aside={
        onStartAgain && (
          <button className="button" onClick={onStartAgain}>
            <RotateCcw size={15} /> Start again
          </button>
        )
      }
    >
      The customer pays and complains on a phone. Crow works it out here. The payment is simulated;
      the finding, the reply, the checks and the approval are Crow itself.
    </PageHeader>
  );
}

function Round({ code, onEnded }: { code: string; onEnded: () => void }) {
  const phone = usePhone(code);
  const startRound = useStartRound(code);
  const [isOnThisScreen, setIsOnThisScreen] = useState(false);
  const [isCodeShown, setIsCodeShown] = useState(false);
  const hasEnded = phone.error instanceof ApiError && phone.error.status === 404;

  useEffect(() => {
    if (hasEnded) onEnded();
  }, [hasEnded, onEnded]);

  const seen = phone.data;
  return (
    <>
      <Heading onStartAgain={seen?.payment ? () => startRound.mutate() : undefined} />
      <Problem error={hasEnded ? null : (phone.error ?? startRound.error)} />
      {seen && (
        <div className="demo">
          {isOnThisScreen ? (
            <section className="handset" aria-label="The customer’s phone">
              <Customer code={code} />
            </section>
          ) : seen.is_open && !isCodeShown ? (
            <Connected phone={seen} onShowCode={() => setIsCodeShown(true)} />
          ) : (
            <ScanCode
              code={code}
              onHide={seen.is_open ? () => setIsCodeShown(false) : undefined}
              onUseThisScreen={() => setIsOnThisScreen(true)}
            />
          )}
          {seen.case_id && seen.problem ? (
            <CrowAtWork key={seen.case_id} caseId={seen.case_id} problem={seen.problem} />
          ) : (
            <CrowAtRest />
          )}
        </div>
      )}
    </>
  );
}

function ScanCode({
  code,
  onHide,
  onUseThisScreen,
}: {
  code: string;
  onHide: (() => void) | undefined;
  onUseThisScreen: () => void;
}) {
  const [isCopied, setIsCopied] = useState(false);
  const address = `${window.location.origin}/phone/${code}`;

  return (
    <Card
      title="Scan with a phone"
      aside={
        onHide && (
          <button className="button" onClick={onHide}>
            Hide
          </button>
        )
      }
    >
      <QRCodeSVG
        className="qr"
        value={address}
        size={300}
        marginSize={2}
        title="Opens the customer’s app"
      />
      <p>Open the phone’s camera, point it here and tap the link. No sign-in is needed.</p>
      {isOnlyHere(window.location.hostname) && (
        <p className="notice">
          Crow runs only on this computer, so a phone cannot open this code. Use the live site, or
          use this screen.
        </p>
      )}
      <p className="link">
        <small>Or type this address</small>
        <b>{address.replace(/^https?:\/\//, "")}</b>
      </p>
      <div className="ways">
        <button
          className="button"
          onClick={() =>
            void navigator.clipboard.writeText(address).then(
              () => setIsCopied(true),
              () => undefined, // Not allowed. The address is on the screen.
            )
          }
        >
          <Copy size={15} /> {isCopied ? "Copied" : "Copy the link"}
        </button>
        <button className="button" onClick={onUseThisScreen}>
          <Laptop size={15} /> No phone? Use this screen
        </button>
      </div>
    </Card>
  );
}

/** What the customer did. The chosen problem stays hidden until Crow has found it. */
function Connected({ phone, onShowCode }: { phone: DemoPhone; onShowCode: () => void }) {
  const { payment, text } = phone;
  return (
    <Card
      title="The customer"
      aside={
        <button className="button" onClick={onShowCode}>
          Show the code
        </button>
      }
    >
      <p className="connected" role="status">
        <Smartphone size={18} />
        {text
          ? "The customer has complained"
          : payment
            ? "Paid. Waiting for the complaint"
            : "Phone connected. Waiting for a payment"}
      </p>
      {payment && (
        <>
          <p className="finding">{money(payment.amount)}</p>
          <dl className="details">
            <dt>From</dt>
            <dd>Kestrel wallet</dd>
            <dt>To</dt>
            <dd>{words(payment.bank)}</dd>
            <dt>Dated</dt>
            <dd>{clock(payment.paid_at)}</dd>
            <dt>Receipt</dt>
            <dd>{payment.reference}</dd>
            <dt>Records</dt>
            <dd>{payment.records}</dd>
          </dl>
          {text && <p className="complaint">{text}</p>}
          <p className="muted small">
            The payment is dated back, so that the problem has had time to show. Crow waits 30
            minutes before it calls a payment stuck.
          </p>
        </>
      )}
    </Card>
  );
}
