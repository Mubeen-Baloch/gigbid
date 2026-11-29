import { pct } from "../lib/format";

export function FitBar({ fit }: { fit?: number | null }) {
  return (
    <div className="fit" title="Share of the job's requirements your portfolio can prove">
      <div className="fitbar" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((fit ?? 0) * 100)} aria-label="Fit">
        <i style={{ width: `${Math.round((fit ?? 0) * 100)}%` }} />
      </div>
      <span className="fitlabel">{fit == null ? "Not analysed" : `Fit ${pct(fit)}`}</span>
    </div>
  );
}

export function RiskBadge({ risk, scam }: { risk?: number | null; scam?: boolean }) {
  if (scam) return <span className="badge scam">Likely scam</span>;
  if (risk == null) return null;
  const level = risk >= 0.5 ? "high" : risk >= 0.25 ? "medium" : "low";
  return <span className={`badge ${level}`}>{level === "low" ? "Low risk" : level === "medium" ? "Some risk" : "High risk"}</span>;
}

export function ActionBadge({ action, status }: { action?: string | null; status?: string }) {
  if (status === "awaiting_approval") return <span className="badge waiting">Ready for review</span>;
  if (!action) return null;
  const label = { bid: "Bid", skip: "Skip", watch: "Watch" }[action] ?? action;
  return <span className={`badge action-${action}`}>{label}</span>;
}
