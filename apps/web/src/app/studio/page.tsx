import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, call } from "../../lib/api/client";
import { useLoad } from "../../lib/hooks";
import { cleanSnippet, humanTitle } from "../../lib/format";
import { ApprovalPanel } from "../../components/ApprovalPanel";
import { EvidenceHover } from "../../components/EvidenceHover";
import { Empty, ErrorState, Loading } from "../../components/States";

/* eslint-disable @typescript-eslint/no-explicit-any */
export default function StudioPage() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const { data, error, loading, reload } = useLoad(() => call(api.GET("/api/proposals/{job_id}", { params: { path: { job_id: id } } })) as Promise<any>, [id]);
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { if (data) { setText(data.draft.cover_letter); setEditing(false); } }, [data]);

  if (loading && !data) return <Loading lines={10} />;
  if (error) {
    return (error as any).status === 404
      ? <Empty title="Nothing waiting for review" action={<Link to={`/jobs/${id}`} className="btn">Back to the job</Link>}>This proposal was already decided, or GigBid is still drafting it.</Empty>
      : <ErrorState error={error} retry={reload} />;
  }
  const d = data;
  const dirty = text !== d.draft.cover_letter;
  const comp = d.compliance ?? {};
  const lastCritique = d.critiques?.[d.critiques.length - 1];

  async function decide(body: any, done: string) {
    setBusy(true);
    setMsg(null);
    try {
      await call(api.POST("/api/proposals/{job_id}/decision", { params: { path: { job_id: id } }, body }));
      setMsg(done);
      if (body.action === "edit") {
        // the graph re-checks the edit and pauses again: poll until the new version is waiting
        for (let i = 0; i < 40; i++) {
          await new Promise((r) => setTimeout(r, 500));
          try {
            const p: any = await call(api.GET("/api/proposals/{job_id}", { params: { path: { job_id: id } } }));
            if (p.draft.version !== d.draft.version) { await reload(); setMsg("Edit saved and re-checked."); return; }
          } catch { /* not paused yet */ }
        }
      } else {
        setTimeout(() => nav(`/jobs/${id}`), 900);
      }
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function regenerate(i: number) {
    const para = d.paragraphs[i];
    const r: any = await call(api.POST("/api/proposals/{job_id}/regenerate", { params: { path: { job_id: id } }, body: { index: i, text: para } }));
    setText(text.replace(para, r.text));
    setEditing(true);
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Proposal for {d.job.title}</h1>
          <p>Highlighted sentences are backed by your portfolio. Hover or tab to one to see the evidence.</p>
        </div>
        <Link className="btn" to={`/jobs/${id}`}>Job details</Link>
      </div>
      {msg && <div className="banner degraded" role="status">{msg}</div>}
      <div className="two-col">
        <section className="sheet" aria-labelledby="draft-h">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
            <h2 id="draft-h">Cover letter <small className="muted">version {d.draft.version}{d.draft.author === "user" ? ", edited by you" : ""}</small></h2>
            <button onClick={() => setEditing(!editing)} aria-pressed={editing}>{editing ? "Show evidence view" : "Edit text"}</button>
          </div>
          {editing ? (
            <label>
              <span className="visually-hidden">Cover letter text</span>
              <textarea data-testid="editor" rows={14} value={text} onChange={(e) => setText(e.target.value)} />
              <span className="hint">Keep the [E1]-style markers next to sentences that cite your work. Your edit is re-checked before it can be sent.</span>
            </label>
          ) : (
            <EvidenceHover text={d.draft.cover_letter} claims={d.draft.claims ?? []} evidence={d.draft.evidence ?? []} />
          )}
          {!editing && (
            <details style={{ marginTop: 12 }}>
              <summary>Regenerate one paragraph</summary>
              {d.paragraphs.map((p: string, i: number) => (
                <div className="para" key={i}><span className="muted">{p.replace(/\s*\[E\d+\]/g, "")}</span><button onClick={() => regenerate(i)}>Regenerate</button></div>
              ))}
            </details>
          )}
          {d.draft.screening_answers?.length > 0 && (
            <>
              <h3 style={{ marginTop: 16 }}>Screening answers</h3>
              {d.draft.screening_answers.map((a: string, i: number) => <p key={i}><b>{d.job.screening_questions?.[i] ?? `Question ${i + 1}`}</b><br />{a.replace(/\s*\[E\d+\]/g, "")}</p>)}
            </>
          )}
        </section>
        <aside className="notes" aria-label="Review notes">
          <section className="sheet">
            <h3>Grounding check</h3>
            <p>{d.verification?.n_claims ?? 0} claims checked. {d.verification?.unsupported_before ?? 0} unsupported removed before review; {d.draft.unsupported_after_verification ?? 0} remain.</p>
            {d.verification?.removed?.length > 0 && (
              <details><summary>Removed sentences</summary>{d.verification.removed.map((s: string) => <p key={s} className="muted"><s>{s}</s></p>)}</details>
            )}
          </section>
          <section className="sheet">
            <h3>Critic</h3>
            {lastCritique ? (
              <>
                <p className={`note ${lastCritique.verdict === "pass" ? "ok" : "critic"}`}>
                  {lastCritique.verdict === "pass" ? "Passed review" : "Sent back"} after {d.critiques.length} review{d.critiques.length > 1 ? "s" : ""}.
                </p>
                {lastCritique.issues.map((i: string) => <p key={i} className="note critic">{i}</p>)}
              </>
            ) : <p className="muted">No review yet.</p>}
          </section>
          <section className="sheet">
            <h3>Compliance</h3>
            {comp.issues?.length ? comp.issues.map((i: any, k: number) => (
              <p key={k} className="note compliance"><b>{i.action}</b>: {i.reason} <small>({i.excerpt})</small></p>
            )) : <p className="note ok">No platform rule issues.</p>}
          </section>
          <section className="sheet">
            <h3>Evidence used</h3>
            <ol style={{ paddingLeft: 18, margin: 0 }}>
              {d.draft.evidence.map((e: any) => <li key={e.id}><span title={cleanSnippet(e.snippet, 400)}>{humanTitle(e.title) || e.id}</span> <small>({e.type.replace("_", " ")})</small></li>)}
            </ol>
          </section>
        </aside>
      </div>
      <ApprovalPanel preview={d.preview} price={d.price} blocked={!!d.blocked} blockReason={comp.block_reason} editing={editing} dirty={dirty} busy={busy}
        onApprove={(connects) => decide({ action: "approve", approved_connects: connects }, "Approved. Submitting to the marketplace.")}
        onSaveEdit={() => decide({ action: "edit", edited_text: text }, "Re-checking your edit…")}
        onReject={(reason) => decide({ action: "reject", reason }, "Rejected.")} />
    </>
  );
}
