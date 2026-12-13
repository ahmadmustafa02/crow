import { CircleAlert } from "lucide-react";
import type { ReactNode } from "react";

export type Tone = "red" | "green" | "yellow" | "blue" | "purple" | "grey";

export function Pill({ tone = "grey", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`pill ${tone}`}>{children}</span>;
}

export function Card({
  title,
  aside,
  className = "",
  children,
}: {
  title: string;
  aside?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={`card ${className}`}>
      <header className="card-header">
        <h2>{title}</h2>
        {aside}
      </header>
      {children}
    </section>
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
