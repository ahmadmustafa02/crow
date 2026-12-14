import { Link, Route, Routes } from "react-router-dom";

import { canDecide, canReadAnalytics, canReadCases, useSession } from "./auth/session";
import { Layout } from "./components/Layout";
import { Analytics } from "./pages/Analytics";
import { Case } from "./pages/Case";
import { Demo } from "./pages/Demo";
import { Queue } from "./pages/Queue";
import { System } from "./pages/System";

export function App() {
  const { user } = useSession();
  return (
    <Routes>
      <Route element={<Layout />}>
        {canReadCases(user) ? (
          <>
            <Route index element={<Queue />} />
            <Route path="cases/:caseId/:tab?" element={<Case />} />
          </>
        ) : (
          <Route index element={<System />} />
        )}
        {canReadAnalytics(user) && <Route path="analytics" element={<Analytics />} />}
        {canDecide(user) && <Route path="demo" element={<Demo />} />}
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

function NotFound() {
  return (
    <main className="card">
      <h1>Nothing to show here</h1>
      <p className="muted">
        The page does not exist, or your role cannot open it. <Link to="/">Go back</Link>
      </p>
    </main>
  );
}
