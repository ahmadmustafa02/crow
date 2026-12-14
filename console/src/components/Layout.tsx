import {
  ChartColumn,
  CircleCheck,
  CirclePlay,
  ClipboardCheck,
  Hand,
  LayoutGrid,
  LogOut,
  type LucideIcon,
} from "lucide-react";
import { Link, Outlet, useLocation, useMatch } from "react-router-dom";

import { useCases, useDemoStatus } from "../api/queries";
import { canDecide, canReadAnalytics, canReadCases, useSession } from "../auth/session";
import { inView, viewOf } from "../lib/board";
import { ROLE_NAMES } from "../lib/format";
import { CrowMark } from "./CrowMark";

export function Layout() {
  const { user, isActive, signOut } = useSession();
  const { pathname, search } = useLocation();
  const isOnQueue = useMatch("/") !== null;
  const open = useCases("open").data;
  const demo = useDemoStatus();
  const view = isOnQueue ? viewOf(new URLSearchParams(search)) : null;
  const count = (name: "waiting" | "person") =>
    open?.filter((item) => inView(item, name, user)).length;

  return (
    <div className="layout">
      <nav className="sidebar" aria-label="Main">
        <Link to="/" className="sidebar-brand" aria-label="Crow, home">
          <CrowMark size={32} />
          <span>Crow</span>
        </Link>
        {canReadCases(user) ? (
          <div className="sidebar-group">
            <NavItem
              to="/"
              icon={LayoutGrid}
              name="All open cases"
              count={open?.length}
              isCurrent={view === "all" || pathname.startsWith("/cases/")}
            />
            <NavItem
              to="/?show=waiting"
              icon={ClipboardCheck}
              name={canDecide(user) ? "Waiting for you" : "Waiting for approval"}
              count={count("waiting")}
              isCurrent={view === "waiting"}
            />
            <NavItem
              to="/?show=person"
              icon={Hand}
              name="Needs a person"
              count={count("person")}
              isCurrent={view === "person"}
            />
            <NavItem
              to="/?show=finished"
              icon={CircleCheck}
              name="Finished"
              isCurrent={view === "finished"}
            />
          </div>
        ) : (
          <div className="sidebar-group">
            <NavItem to="/" icon={LayoutGrid} name="System" isCurrent={isOnQueue} />
          </div>
        )}
        {(canReadAnalytics(user) || demo.data?.is_enabled) && (
          <div className="sidebar-group">
            {canReadAnalytics(user) && (
              <NavItem
                to="/analytics"
                icon={ChartColumn}
                name="Analytics"
                isCurrent={pathname === "/analytics"}
              />
            )}
            {demo.data?.is_enabled && (
              <NavItem
                to="/demo"
                icon={CirclePlay}
                name="Live demo"
                isCurrent={pathname === "/demo"}
              />
            )}
          </div>
        )}
        <div className="sidebar-user">
          <div className="user" title={`${user.name}, ${ROLE_NAMES[user.role]}`}>
            <span className="avatar">{initials(user.name)}</span>
            <span className="sidebar-name">
              <b>{user.name}</b>
              <small>{ROLE_NAMES[user.role]}</small>
            </span>
          </div>
          <button className="nav-item" title="Sign out" onClick={() => void signOut()}>
            <LogOut size={19} /> <span className="sidebar-name">Sign out</span>
          </button>
        </div>
      </nav>
      <div className="page">
        {!isActive && <p className="notice">Updates are paused while you are away.</p>}
        <Outlet />
      </div>
    </div>
  );
}

function NavItem({
  to,
  icon: Icon,
  name,
  count,
  isCurrent,
}: {
  to: string;
  icon: LucideIcon;
  name: string;
  count?: number | undefined;
  isCurrent: boolean;
}) {
  return (
    <Link to={to} className="nav-item" title={name} aria-current={isCurrent ? "page" : undefined}>
      <Icon size={19} />
      <span className="sidebar-name">{name}</span>{" "}
      {count !== undefined && <span className="nav-count">{count}</span>}
    </Link>
  );
}

function initials(name: string): string {
  const parts = name.split(" ");
  return `${parts[0]?.charAt(0) ?? ""}${parts.length > 1 ? (parts.at(-1)?.charAt(0) ?? "") : ""}`;
}
