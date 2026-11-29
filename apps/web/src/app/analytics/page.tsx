import { api, call } from "../../lib/api/client";
import { pct } from "../../lib/format";
import { useLoad } from "../../lib/hooks";
import { Empty, ErrorState, Loading } from "../../components/States";

/* eslint-disable @typescript-eslint/no-explicit-any */
export default function AnalyticsPage() {
  const { data, error, loading, reload } = useLoad(() => call(api.GET("/api/analytics")), [], 15000);
  if (loading && !data) return <Loading lines={6} />;
  if (error) return <ErrorState error={error} retry={reload} />;
  const a = data!;
  const f = a.funnel as Record<string, number>;
  const max = Math.max(1, ...Object.values(f));
  const b = a.declared_budgets as any;
  return (
    <>
      <div className="page-head"><div><h1>Analytics</h1><p>What you spent, what came back, and what each proposal cost to produce.</p></div></div>
      <div className="stats">
        <div className="stat"><b>{pct(a.reply_rate)}</b>reply rate on {a.proposals_submitted} proposals</div>
        <div className="stat"><b>{pct(a.hire_rate)}</b>hire rate ({a.hires} hired)</div>
        <div className="stat"><b>{a.connects_spent}</b>Connects spent</div>
        <div className="stat"><b>${a.cost_per_proposal_usd.toFixed(4)}</b>model cost per proposal (budget ${b?.usd_per_proposal})</div>
        <div className="stat"><b>{a.p95_latency_s}s</b>p95 time per job (budget {b?.p95_latency_s_per_job}s)</div>
      </div>
      <div className="two-col">
        <section className="sheet funnel"><h2>Funnel</h2>
          <div className="bars">{Object.entries(f).map(([k, n]) => (
            <div className="barrow" key={k}><span>{k.replace(/_/g, " ")}</span><span className="track"><i style={{ width: `${(n / max) * 100}%` }} /></span><span>{n}</span></div>
          ))}</div>
        </section>
        <section className="sheet"><h2>Top rejection reasons</h2>
          {a.top_rejection_reasons.length === 0 ? <p className="muted">No rejected drafts yet.</p> :
            <ol>{a.top_rejection_reasons.map((r: any) => <li key={r.reason}>{r.reason} <small className="muted">({r.count})</small></li>)}</ol>}
        </section>
      </div>
      <section className="sheet"><h2>Reply rate by category</h2>
        {a.by_category.length === 0 ? <Empty title="No outcomes yet">Approve a few proposals; replies and hires show up here as clients respond.</Empty> : (
          <div className="bars">{a.by_category.map((c: any) => (
            <div className="barrow" key={c.category}><span>{c.category.replace(/_/g, " ")}</span><span className="track"><i style={{ width: `${c.reply_rate * 100}%` }} /></span><span>{pct(c.reply_rate)} of {c.submitted}</span></div>
          ))}</div>
        )}
      </section>
    </>
  );
}
