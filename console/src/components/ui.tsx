import { CircleAlert, Clock, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import type { CaseSummary, SlaBand } from "../api/types";
import { BAND_NAMES, timeLeft } from "../lib/format";

export type Tone = "red" | "green" | "yellow" | "blue" | "purple" | "grey";

export function Pill({ tone = "grey", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`pill ${tone}`}>{children}</span>;
}

export function Card({
  title,
  note,
  aside,
  className = "",
  children,
}: {
  title: string;
  note?: ReactNode;
  aside?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={`card ${className}`}>
      <header className="card-header">
        <h2>{title}</h2>
        {note && <span className="card-note">{note}</span>}
        {aside}
      </header>
      {children}
    </section>
  );
}

/** The card at the top of a page that says what the page is. */
export function PageHeader({
  title,
  children,
  aside,
}: {
  title: string;
  children?: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <header className="card page-header">
      <div>
        <h1>{title}</h1>
        {children && <p>{children}</p>}
      </div>
      {aside}
    </header>
  );
}

export function Problem({ error }: { error: Error | null }) {
  if (error === null) return null;
  return (
    <p className="notice error" role="alert">
      <CircleAlert size={15} /> {error.message}
    </p>
  );
}

const BAND_TONES: Record<SlaBand, string> = {
  breached: "solid-red",
  critical: "red",
  at_risk: "yellow",
  normal: "green",
};

/** How close a case is to its deadline, e.g. Critical. */
export function Band({ item }: { item: CaseSummary }) {
  return (
    <span className="deadline">
      <span className={`pill ${BAND_TONES[item.sla_band]}`}>
        {item.sla_band === "normal" ? <Clock size={13} /> : <TriangleAlert size={13} />}
        {BAND_NAMES[item.sla_band]}
      </span>
      <span>{timeLeft(item)}</span>
    </span>
  );
}

const AVATAR_COLOURS = 6;

/** Customers are known by a reference and not by name, so this shows its last two digits. */
export function CustomerAvatar({ reference }: { reference: string }) {
  const digits = reference.slice(-2);
  return (
    <span className={`avatar colour-${Number(digits) % AVATAR_COLOURS}`} aria-hidden="true">
      {digits}
    </span>
  );
}
