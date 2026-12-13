import { Link, Route, Routes } from "react-router-dom";

import { canReadCases, useSession } from "./auth/session";
import { Layout } from "./components/Layout";
import { Case } from "./pages/Case";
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
