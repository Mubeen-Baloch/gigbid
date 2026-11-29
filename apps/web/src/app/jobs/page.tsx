import { Link, useParams } from "react-router-dom";
import { api, call } from "../../lib/api/client";
import { budget, cleanSnippet, humanTitle, money, pct, STATUS_LABEL, weeks } from "../../lib/format";
import { useLoad } from "../../lib/hooks";
import { ActionBadge, FitBar, RiskBadge } from "../../components/Badges";
import { ErrorState, Loading } from "../../components/States";

/* eslint-disable @typescript-eslint/no-explicit-any */
export default function JobDetailPage() {
  const { id = "" } = useParams();
  const { data, error, loading, reload } = useLoad(() => call(api.GET("/api/jobs/{job_id}", { params: { path: { job_id: id } } })), [id], 4000);
  if (loading && !data) return <Loading lines={8} />;
  if (error) return <ErrorState error={error} retry={reload} />;
  const v = (data!.values ?? {}) as any;
  const job = data!.job as any;
  const spec = v.analyses?.job_spec, risk = v.analyses?.risk, fit = v.analyses?.fit, price = v.price, decision = v.decision;

  async function analyse(force: boolean) {
    await call(api.POST("/api/jobs/{job_id}/analyze", { params: { path: { job_id: id }, query: { force } } }));
    reload();
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{job?.title ?? id}</h1>
          <p>{budget(job?.budget)}, {job?.connects_cost ?? "?"} Connects to bid. Status: {STATUS_LABEL[v.status] ?? v.status ?? "not analysed"}.</p>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {data!.interrupt && <Link className="btn primary" to={`/studio/${id}`}>Review proposal</Link>}
          {!v.status && <button className="ink" onClick={() => analyse(false)}>Analyse this job</button>}
          {(v.status === "skipped" || v.status === "watch") && !risk?.is_scam && <button onClick={() => analyse(true)}>Draft a proposal anyway</button>}
          <Link className="btn" to={`/runs/${encodeURIComponent(data!.thread_id)}`}>See the agent run</Link>
        </div>
      </div>
      {risk?.injection_detected && (
        <div className="banner flag" role="note">This post contains instructions aimed at AI tools. GigBid ignored them; they are listed in the risk report.</div>
      )}
      <div className="two-col">
        <div>
          <section className="sheet" aria-labelledby="matrix-h">
            <h2 id="matrix-h">What the client needs, and your proof</h2>
            {!fit ? <p className="muted">Matching requirements to your portfolio…</p> : (
              <table className="matrix">
                <thead><tr><th scope="col">Requirement</th><th scope="col">Strength</th><th scope="col">Evidence from your portfolio</th></tr></thead>
                <tbody>
                  {fit.matrix.map((m: any) => (
                    <tr key={m.requirement}>
                      <td>{m.requirement}</td>
                      <td><span className={`strength ${m.strength}`}>{{ strong: "Proven", partial: "Related", none: "No evidence" }[m.strength as string]}</span></td>
                      <td>{m.evidence.length ? m.evidence.slice(0, 2).map((e: any) => (
                        <span key={e.id} className="evi" title={cleanSnippet(e.snippet, 400)}>{humanTitle(e.title) || e.id} <small>({e.type.replace("_", " ")})</small></span>
                      )) : <small>Nothing in your portfolio shows this</small>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
          <section className="sheet">
            <h2>Job spec</h2>
            {!spec ? <p className="muted">Reading the post…</p> : (
              <dl className="kv">
                <dt>Deliverables</dt><dd>{spec.deliverables?.join(", ") || "—"}</dd>
                <dt>Timeline</dt><dd>{weeks(spec.timeline_weeks)}</dd>
                <dt>Client industry</dt><dd>{spec.client_industry ?? "—"}</dd>
                <dt>Implied needs</dt><dd>{spec.hidden_needs?.join(", ") || "—"}</dd>
                <dt>Screening questions</dt><dd>{spec.screening_questions?.length ? spec.screening_questions.join(" / ") : "None"}</dd>
              </dl>
            )}
          </section>
          <section className="sheet">
            <h2>The post</h2>
            <p style={{ whiteSpace: "pre-wrap" }}>{job?.description}</p>
          </section>
        </div>
        <aside>
          <section className="sheet">
            <h2>Recommendation</h2>
            <div style={{ display: "flex", gap: 8, marginBottom: 10 }}><ActionBadge action={decision?.action} /><RiskBadge risk={risk?.risk_score} scam={risk?.is_scam} /></div>
            <FitBar fit={fit?.fit_score} />
            <ul>{decision?.reasons?.map((r: string) => <li key={r}>{r}</li>)}</ul>
          </section>
          <section className="sheet">
            <h2>Risk report</h2>
            {!risk ? <p className="muted">Checking the client…</p> : (
              <>
                <p>{risk.summary}</p>
                <dl className="kv"><dt>Risk</dt><dd>{pct(risk.risk_score)}</dd><dt>Client quality</dt><dd>{pct(risk.client_quality)}</dd></dl>
                <ul>{risk.flags.map((f: any, i: number) => <li key={i}><span className={`badge ${f.severity}`}>{f.kind.replace("_", " ")}</span> {f.evidence}</li>)}</ul>
              </>
            )}
          </section>
          {price && (
            <section className="sheet">
              <h2>Price</h2>
              <p><b style={{ fontSize: "var(--s2)", fontFamily: "var(--display)" }}>{money(price.amount, price.budget_type === "hourly" ? "/h" : "")}</b> <small>floor {money(price.floor)}</small></p>
              <ul>{price.rationale.map((r: string) => <li key={r}>{r}</li>)}</ul>
            </section>
          )}
        </aside>
      </div>
    </>
  );
}
