import { useState } from "react";
import { Link } from "react-router-dom";
import { api, call, type JobRow } from "../../lib/api/client";
import { budget, money, STATUS_LABEL } from "../../lib/format";
import { useLoad } from "../../lib/hooks";
import { ActionBadge, FitBar, RiskBadge } from "../../components/Badges";
import { Empty, ErrorState, Loading } from "../../components/States";

export default function InboxPage() {
  const [q, setQ] = useState("");
  const [action, setAction] = useState("");
  const { data, error, loading, reload } = useLoad(() => call(api.GET("/api/jobs", { params: { query: { q, action: action || undefined } } })), [q, action], 5000);
  const [scouting, setScouting] = useState(false);

  async function scout() {
    setScouting(true);
    try { await call(api.POST("/api/jobs/scout")); setTimeout(reload, 1500); } finally { setScouting(false); }
  }
  async function skip(j: JobRow) {
    await call(api.POST("/api/jobs/{job_id}/skip", { params: { path: { job_id: j.job_id } } }));
    reload();
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Job inbox</h1>
          <p>New jobs ranked by how well your portfolio proves the fit. Drafts ready for review are at the top.</p>
        </div>
        <button className="ink" onClick={scout} disabled={scouting}>{scouting ? "Searching…" : "Find new jobs"}</button>
      </div>
      <div className="toolbar">
        <label className="visually-hidden" htmlFor="q">Search jobs</label>
        <input id="q" type="search" placeholder="Search titles and posts" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="visually-hidden" htmlFor="act">Recommendation</label>
        <select id="act" value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">All recommendations</option><option value="bid">Bid</option><option value="watch">Watch</option><option value="skip">Skip</option>
        </select>
      </div>
      {loading && !data ? <Loading lines={6} /> : error ? <ErrorState error={error} retry={reload} /> : !data?.length ? (
        <Empty title="No jobs yet" action={<button onClick={scout}>Find new jobs</button>}>GigBid checks your saved searches on a schedule. Run a search now to fill the inbox.</Empty>
      ) : (
        <ul className="joblist" data-testid="inbox">
          {data.map((j) => (
            <li key={j.job_id} className={j.status === "awaiting_approval" ? "waiting" : ""} data-testid="job-row">
              <div className="fitcell"><FitBar fit={j.fit} /></div>
              <div style={{ minWidth: 0 }}>
                <Link className="title" to={j.status === "awaiting_approval" ? `/studio/${j.job_id}` : `/jobs/${j.job_id}`}>{j.title || j.job_id}</Link>
                <span className="sub"><span>{budget(j.budget)}</span><span>{STATUS_LABEL[j.status] ?? j.status}</span>{j.skills.slice(0, 3).map((s) => <span key={s}>{s}</span>)}</span>
              </div>
              <div className="hide-sm" style={{ display: "flex", gap: 6, flexWrap: "wrap" }}><ActionBadge action={j.action} status={j.status} /><RiskBadge risk={j.risk} scam={j.is_scam} /></div>
              <div className="num hide-sm">{money(j.price, j.budget?.type === "hourly" ? "/h" : "")}<br /><small>{j.connects ?? "—"} Connects</small></div>
              <div className="num">{j.status !== "skipped" && j.status !== "submitted" && <button onClick={() => skip(j)} aria-label={`Skip ${j.title}`}>Skip</button>}</div>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
