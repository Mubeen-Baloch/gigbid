import { Link } from "react-router-dom";
import { api, call, type JobRow } from "../../lib/api/client";
import { money, pct } from "../../lib/format";
import { useLoad } from "../../lib/hooks";
import { Empty, ErrorState, Loading } from "../../components/States";

const COLUMNS = [["drafted", "Drafted"], ["submitted", "Submitted"], ["viewed", "Viewed"], ["replied", "Replied"],
  ["interview", "Interview"], ["hired", "Hired"], ["lost", "Lost"]] as const;

export default function PipelinePage() {
  const { data, error, loading, reload } = useLoad(() => call(api.GET("/api/jobs", { params: { query: { limit: 500 } } })), [], 8000);
  const sync = async () => { await call(api.POST("/api/messages/sync")); setTimeout(reload, 1200); };
  if (loading && !data) return <Loading lines={5} />;
  if (error) return <ErrorState error={error} retry={reload} />;
  const by = (stage: string) => (data ?? []).filter((j: JobRow) => j.stage === stage);
  const any = COLUMNS.some(([k]) => by(k).length);
  return (
    <>
      <div className="page-head">
        <div><h1>Pipeline</h1><p>Every proposal you approved, moved along as the marketplace reports views, replies and hires.</p></div>
        <button onClick={sync}>Check for updates</button>
      </div>
      {!any ? <Empty title="No proposals yet">Approve a draft from the inbox and it appears here.</Empty> : (
        <div className="board" data-testid="board">
          {COLUMNS.map(([k, label]) => (
            <section className="col" key={k} aria-label={label}>
              <h3>{label}<span className="muted">{by(k).length}</span></h3>
              {by(k).map((j) => (
                <Link key={j.job_id} className="slip" to={k === "drafted" ? `/studio/${j.job_id}` : `/jobs/${j.job_id}`}>
                  <span className="t">{j.title}</span><small>{money(j.price)}, fit {pct(j.fit)}</small>
                </Link>
              ))}
            </section>
          ))}
        </div>
      )}
    </>
  );
}
