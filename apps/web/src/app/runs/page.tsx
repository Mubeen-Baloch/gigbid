import { Link, useParams } from "react-router-dom";
import { api, call } from "../../lib/api/client";
import { ago, STATUS_LABEL } from "../../lib/format";
import { useLoad, useRunEvents } from "../../lib/hooks";
import { RunTimeline } from "../../components/RunTimeline";
import { Empty, ErrorState, Loading } from "../../components/States";

/* eslint-disable @typescript-eslint/no-explicit-any */
export function RunsList() {
  const { data, error, loading, reload } = useLoad(() => call(api.GET("/api/runs")), [], 5000);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorState error={error} retry={reload} />;
  return (
    <>
      <div className="page-head"><div><h1>Agent runs</h1><p>Every analysis, draft and approval, with each agent's steps and tool calls.</p></div></div>
      {!data?.length ? <Empty title="No runs yet">Runs appear as soon as GigBid analyses a job.</Empty> : (
        <ul className="joblist">
          {data.map((r) => (
            <li key={r.id} style={{ gridTemplateColumns: "1fr 160px 140px 120px" }}>
              <Link className="title" to={`/runs/${encodeURIComponent(r.thread_id)}`}>{r.thread_id.split(":").slice(2).join(":")}</Link>
              <span>{STATUS_LABEL[r.status] ?? r.status}</span>
              <small className="muted">{r.kind}, {r.op}</small>
              <small className="muted">{ago(r.started_at)}</small>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

export default function RunPage() {
  const { id = "" } = useParams();
  const { data, error, loading, reload } = useLoad(() => call(api.GET("/api/runs/{thread_id}", { params: { path: { thread_id: id } } })), [id], 6000);
  const { events, connected } = useRunEvents(id);
  if (loading && !data) return <Loading lines={6} />;
  if (error) return <ErrorState error={error} retry={reload} />;
  const v = data!.values as any;
  const usage = (v.usage ?? []) as any[];
  const replay = async (cp: string) => { await call(api.POST("/api/runs/{thread_id}/replay", { params: { path: { thread_id: id } }, body: { checkpoint_id: cp } })); };
  const retry = async () => { await call(api.POST("/api/runs/{thread_id}/retry", { params: { path: { thread_id: id } } })); setTimeout(reload, 1000); };
  const jobId = id.split(":")[2];
  return (
    <>
      <div className="page-head">
        <div><h1>Run for {v.job?.title ?? jobId}</h1><p>Status: {STATUS_LABEL[v.status] ?? v.status}. {v.steps ?? 0} steps, {v.tokens ?? 0} tokens.</p></div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {data!.interrupt && <Link className="btn primary" to={`/studio/${jobId}`}>Review proposal</Link>}
          {["degraded_queued", "dead_letter", "needs_attention"].includes(v.status) && <button onClick={retry}>Retry from last step</button>}
          {data!.runs.at(-1)?.trace_url && <a className="btn" href={data!.runs.at(-1)!.trace_url!} target="_blank" rel="noreferrer">Open full trace</a>}
        </div>
      </div>
      {v.attention_reason && <div className="banner flag" role="status">{v.attention_reason}</div>}
      <div className="two-col">
        <section className="sheet" aria-labelledby="tl-h">
          <h2 id="tl-h">Steps <span className="live">{connected && <><i aria-hidden /> live</>}</span></h2>
          <RunTimeline events={events} />
        </section>
        <aside>
          <section className="sheet">
            <h3>Cost and tokens by agent</h3>
            {usage.length === 0 ? <p className="muted">No model calls yet.</p> : (
              <table className="matrix"><thead><tr><th>Agent</th><th>Model</th><th>Tokens</th><th>USD</th></tr></thead>
                <tbody>{usage.map((u, i) => <tr key={i}><td>{u.node}</td><td><small>{u.model}</small></td><td>{u.input_tokens + u.output_tokens}</td><td>{u.usd.toFixed(4)}</td></tr>)}</tbody></table>
            )}
          </section>
          <section className="sheet">
            <h3>Checkpoints</h3>
            <p className="muted">Replay the job from any step. Submits are idempotent, so a replay never sends twice.</p>
            <ol style={{ paddingLeft: 18 }}>
              {data!.history.slice().reverse().map((h: any) => (
                <li key={h.checkpoint_id}><small>{h.next.join(", ") || "end"}</small> {h.next.length > 0 && <button className="linklike" onClick={() => replay(h.checkpoint_id)}>Replay from here</button>}</li>
              ))}
            </ol>
          </section>
          <section className="sheet"><h3>Trace ids</h3>{data!.runs.map((r) => <p key={r.id} className="muted">{r.op}: {r.trace_id}</p>)}</section>
        </aside>
      </div>
    </>
  );
}
