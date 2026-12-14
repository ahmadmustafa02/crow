import { Link, Route, Routes } from "react-router-dom";

import {
  canDecide,
  canPauseAgents,
  canReadAnalytics,
  canReadCases,
  useSession,
} from "./auth/session";
import { Layout } from "./components/Layout";
import { Agents } from "./pages/Agents";
import { Analytics } from "./pages/Analytics";
import { Case } from "./pages/Case";
import { ControlRoom } from "./pages/ControlRoom";
import { Demo } from "./pages/Demo";
import { Finished, ManualReview } from "./pages/Lists";
import { MissingMoney } from "./pages/MissingMoney";
import { Overview } from "./pages/Overview";
import { Queue } from "./pages/Queue";

export function App() {
  const { user } = useSession();
  return (
    <Routes>
      <Route element={<Layout />}>
        {canReadCases(user) ? (
          <>
            <Route index element={<Queue />} />
            <Route path="control-room" element={<ControlRoom />} />
            <Route path="missing-money" element={<MissingMoney />} />
            <Route path="review" element={<ManualReview />} />
            <Route path="finished" element={<Finished />} />
            <Route path="cases/:caseId/:tab?" element={<Case />} />
          </>
        ) : (
          <Route index element={<Agents />} />
        )}
        {canReadAnalytics(user) && (
          <>
            <Route path="overview" element={<Overview />} />
            <Route path="analytics" element={<Analytics />} />
          </>
        )}
        {canReadCases(user) && canPauseAgents(user) && <Route path="agents" element={<Agents />} />}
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
