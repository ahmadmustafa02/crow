import { ChainCheck } from "../components/ChainCheck";

/** Where an administrator lands. They run the platform but may not read cases. */
export function System() {
  return (
    <main className="narrow">
      <section className="card">
        <h1>System</h1>
        <p className="muted">
          Administrators run the platform and have no access to what is in a case.
        </p>
      </section>
      <ChainCheck />
    </main>
  );
}
