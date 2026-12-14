import {
  Bell,
  ChartColumn,
  CircleCheck,
  FileSearch,
  FlaskConical,
  Gauge,
  GitCompareArrows,
  House,
  Inbox,
  LogOut,
  type LucideIcon,
  OctagonPause,
  Radar,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";

import { useAgents, useCases, useDemoStatus } from "../api/queries";
import type { CaseSummary, User } from "../api/types";
import { canPauseAgents, canReadAnalytics, canReadCases, useSession } from "../auth/session";
import { inView } from "../lib/board";
import { ROLE_NAMES, dayAndTime, initials } from "../lib/format";
import { Blocks } from "./Blocks";
import { CrowMark } from "./CrowMark";
import { Band } from "./ui";

interface Page {
  to: string;
  name: string;
  icon: LucideIcon;
  /** The icon in the strip on the left, where it differs. */
  mark?: LucideIcon;
  count?: number | undefined;
}

export function Layout() {
  const { user, isActive, signOut } = useSession();
  const { pathname } = useLocation();
  const cases = useCases("open");
  const open = cases.data;
  const agents = useAgents();
  const demo = useDemoStatus();
  const waiting = open?.filter((item) => inView(item, "waiting", user)).length;
  // The menu and the bar at the top appear whole, and not one item after the other.
  const isLoading = cases.isLoading || demo.isLoading || agents.isLoading;
  const groups = pagesFor(user, open, demo.data?.is_enabled ?? false);
  const current = (to: string) =>
    pathname === to || (to === "/" && pathname.startsWith("/cases/")) ? "page" : undefined;

  return (
    <div className="layout">
      <nav className="rail" aria-label="Shortcuts">
        <Link to="/" className="rail-brand" aria-label="Crow, home">
          <CrowMark size={26} />
        </Link>
        {isLoading && (
          <div className="rail-group">
            <Blocks count={4} height={44} />
          </div>
        )}
        {!isLoading &&
          groups.map((pages, index) => (
            <div className="rail-group" key={index}>
              {pages.map(({ to, name, icon, mark: Icon = icon }) => (
                <Link
                  key={to}
                  to={to}
                  className="round"
                  title={name}
                  aria-label={name}
                  aria-current={current(to)}
                >
                  <Icon size={18} />
                  {to === "/" && waiting ? <span className="badge">{waiting}</span> : null}
                </Link>
              ))}
            </div>
          ))}
        <button
          className="round rail-end"
          title="Sign out"
          aria-label="Sign out"
          onClick={() => void signOut()}
        >
          <LogOut size={18} />
        </button>
      </nav>
      <div className="page">
        {isLoading && (
          <div className="top-bar">
            <Blocks height={44} />
          </div>
        )}
        {!isLoading && (
          <header className="top-bar">
            <nav aria-label="Main">
              {groups.flat().map(({ to, name, icon: Icon, count }) => (
                <Link key={to} to={to} className="tab" aria-current={current(to)}>
                  <Icon size={16} /> {name} {count !== undefined && <small>{count}</small>}
                </Link>
              ))}
            </nav>
            {canReadCases(user) && <Find />}
            <span className="spacer" />
            <AgentsChip />
            <div className="user">
              <span className="avatar">{initials(user.name)}</span>
              <span>
                <b>{user.name}</b>
                <small>{ROLE_NAMES[user.role]}</small>
              </span>
            </div>
            {open && <Reminders cases={open} />}
          </header>
        )}
        <PausedBanner />
        {!isActive && <p className="notice">Updates are paused while you are away.</p>}
        <Outlet />
      </div>
    </div>
  );
}

function pagesFor(user: User, open: CaseSummary[] | undefined, hasDemo: boolean): Page[][] {
  if (!canReadCases(user)) return [[{ to: "/", name: "Agent control", icon: SlidersHorizontal }]];
  const cases: Page[] = [
    { to: "/", name: "Queue", icon: Inbox, mark: House },
    { to: "/control-room", name: "Control room", icon: Radar },
    { to: "/missing-money", name: "Missing money", icon: FileSearch },
    {
      to: "/review",
      name: "Manual review",
      icon: GitCompareArrows,
      count: open?.filter((item) => inView(item, "person", user)).length,
    },
    { to: "/finished", name: "Finished", icon: CircleCheck },
  ];
  if (hasDemo) cases.push({ to: "/demo", name: "Live demo", icon: FlaskConical });
  const oversight: Page[] = [];
  if (canReadAnalytics(user)) {
    oversight.push(
      { to: "/overview", name: "Overview", icon: Gauge },
      { to: "/analytics", name: "Analytics", icon: ChartColumn },
    );
  }
  if (canPauseAgents(user)) {
    oversight.push({ to: "/agents", name: "Agent control", icon: SlidersHorizontal });
  }
  return oversight.length > 0 ? [cases, oversight] : [cases];
}

function Find() {
  const navigate = useNavigate();
  const [typed, setTyped] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!typed.trim()) return;
    void navigate(`/?find=${encodeURIComponent(typed.trim())}#cases`);
    setTyped("");
  }
  return (
    <form className="find" role="search" onSubmit={submit}>
      <label>
        <Search size={16} />
        <input
          aria-label="Find a case"
          placeholder="Case, customer or amount"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
      </label>
    </form>
  );
}

function AgentsChip() {
  const { data } = useAgents();
  if (!data) return null;
  return (
    <span className={data.is_paused ? "chip agents paused" : "chip agents"}>
      {data.is_paused ? "Agents paused" : "Agents running"}
    </span>
  );
}

function PausedBanner() {
  const { data } = useAgents();
  if (!data?.is_paused) return null;
  return (
    <p className="paused-banner" role="status">
      <OctagonPause size={17} /> The AI agents are paused, so no case moves on by itself.
      {data.reason && ` Reason: ${data.reason}`}
    </p>
  );
}

/** The next deadlines, with a dot on the bell when one of them is close. */
function Reminders({ cases }: { cases: CaseSummary[] }) {
  const isUrgent = cases.some((item) => item.sla_band !== "normal");
  return (
    <details className="reminders">
      <summary className="round" aria-label="Next deadlines">
        <Bell size={17} />
        {isUrgent && <i />}
      </summary>
      <div className="card">
        <h2>Next deadlines</h2>
        {cases.length === 0 && <p className="muted">No case is open.</p>}
        {cases.slice(0, 4).map((item) => (
          <Link key={item.id} to={`/cases/${item.id}`} className="row">
            <div>
              <b>{item.reference}</b>
              <small>Due {dayAndTime(item.deadline_at)}</small>
            </div>
            <Band item={item} />
          </Link>
        ))}
      </div>
    </details>
  );
}
