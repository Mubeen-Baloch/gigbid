import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { api, call } from "../lib/api/client";
import { useAuth } from "../lib/auth";
import { useLoad } from "../lib/hooks";

const NAV = [
  ["/inbox", "Job inbox"], ["/pipeline", "Pipeline"], ["/messages", "Messages"], ["/runs", "Agent runs"],
  ["/analytics", "Analytics"], ["/settings", "Settings"],
] as const;

export function DegradedBanner() {
  const { data } = useLoad(() => call(api.GET("/api/health/marketplace")), [], 15000);
  const m = data?.marketplace as { ok?: boolean; error?: string } | undefined;
  if (!m || m.ok !== false) return null;
  return (
    <div className="banner degraded" role="status" data-testid="degraded-banner">
      <span><b>Marketplace unavailable.</b> New jobs and approvals are queued and will be processed when it's back.</span>
    </div>
  );
}

export function Shell() {
  const { user, signOut } = useAuth();
  const nav = useNavigate();
  const { data: pending } = useLoad(() => call(api.GET("/api/approvals")), [], 10000);
  return (
    <div className="shell">
      <nav className="rail" aria-label="Main">
        <NavLink to="/inbox" className="brand"><span className="brand-mark" aria-hidden />GigBid</NavLink>
        {NAV.map(([to, label]) => (
          <NavLink key={to} to={to} className="nav">
            {label}
            {to === "/inbox" && pending && pending.length > 0 && <span className="count" aria-label={`${pending.length} waiting for approval`}>{pending.length}</span>}
          </NavLink>
        ))}
        <div className="spacer" />
        <div className="who">{user?.email}</div>
        <button className="linklike" style={{ padding: "0 10px", textAlign: "left" }} onClick={() => { signOut(); nav("/login"); }}>Sign out</button>
      </nav>
      <main id="main">
        <DegradedBanner />
        <Outlet />
      </main>
    </div>
  );
}
