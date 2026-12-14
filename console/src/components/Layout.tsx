import { LayoutGrid, LogOut } from "lucide-react";
import { Link, Outlet, useMatch } from "react-router-dom";

import { useDemoStatus } from "../api/queries";
import { canReadAnalytics, useSession } from "../auth/session";
import { ROLE_NAMES } from "../lib/format";
import { CrowMark } from "./CrowMark";

export function Layout() {
  const { user, isActive, signOut } = useSession();
  const isOnAnalytics = useMatch("/analytics") !== null;
  const isOnDemo = useMatch("/demo") !== null;
  const demo = useDemoStatus();
  return (
    <div className="layout">
      <nav className="rail" aria-label="Main">
        <CrowMark size={28} />
        <Link to="/" aria-label="Home" className="rail-link">
          <LayoutGrid size={18} />
        </Link>
      </nav>
      <div className="page">
        <header className="top-bar">
          <Link to="/" className={isOnAnalytics || isOnDemo ? "top-tab" : "top-tab active"}>
            {user.role === "administrator" ? "System" : "Queue"}
          </Link>
          {canReadAnalytics(user) && (
            <Link to="/analytics" className={isOnAnalytics ? "top-tab active" : "top-tab"}>
              Analytics
            </Link>
          )}
          {demo.data?.is_enabled && (
            <Link to="/demo" className={isOnDemo ? "top-tab active" : "top-tab"}>
              Live demo
            </Link>
          )}
          <span className="spacer" />
          {!isActive && <span className="chip muted">Updates paused while you are away</span>}
          <div className="chip user">
            <span className="avatar">{initials(user.name)}</span>
            <span>
              <b>{user.name}</b>
              <small>{ROLE_NAMES[user.role]}</small>
            </span>
          </div>
          <button className="chip" onClick={() => void signOut()}>
            <LogOut size={15} /> Sign out
          </button>
        </header>
        <Outlet />
      </div>
    </div>
  );
}

function initials(name: string): string {
  const parts = name.split(" ");
  return `${parts[0]?.charAt(0) ?? ""}${parts.length > 1 ? (parts.at(-1)?.charAt(0) ?? "") : ""}`;
}
