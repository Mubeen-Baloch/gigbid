import type { RunEvent } from "../lib/hooks";

const NODE_LABEL: Record<string, string> = {
  intake: "Loaded the job", analyst: "Job Analyst extracted the spec", risk: "Risk Assessor checked the client and post",
  matcher: "Fit Matcher mapped requirements to evidence", decide: "Decided bid, watch or skip", pricing: "Pricing Strategist set a price",
  writer: "Proposal Writer drafted", verifier: "Checked every claim against evidence", critic: "Critic reviewed the draft",
  compliance: "Compliance Guard applied platform rules", preview: "Prepared the dry-run preview", approval: "Waiting for your approval",
  apply_edit: "Applied your edit and re-checked it", submit: "Submitted to the marketplace", load_thread: "Read the client thread",
  classify: "Classified the client's message", draft_reply: "Drafted a reply", reply_preview: "Prepared the preview",
  reply_approval: "Waiting for your approval", send: "Sent the reply",
};

export function RunTimeline({ events }: { events: RunEvent[] }) {
  const rows = events.filter((e) => (e.kind === "node" && (e.event === "end" || e.event === "dead_letter" || e.event === "degraded" || e.event === "budget"))
    || e.kind === "tool" || e.kind === "interrupt" || e.kind === "run");
  if (!rows.length) return <p className="muted">Waiting for the first step…</p>;
  return (
    <ol className="timeline" data-testid="timeline">
      {rows.map((e) => {
        if (e.kind === "tool")
          return <li key={e.id} className={e.ok === false ? "error" : ""}><span className="tool">{String(e.agent)} called {String(e.tool)}{e.ok === false ? ` (failed: ${String(e.error ?? "").slice(0, 80)})` : ` in ${Number(e.latency_s ?? 0).toFixed(2)}s`}</span></li>;
        if (e.kind === "interrupt") return <li key={e.id} className="interrupt"><b>Paused for your approval</b></li>;
        if (e.kind === "run") return <li key={e.id} className={e.event === "end" ? "end" : ""}>{e.event === "start" ? `Run started (${String(e.op)})` : `Run finished: ${String(e.status)}`}</li>;
        const err = e.event !== "end";
        return (
          <li key={e.id} className={err ? "error" : "end"}>
            {NODE_LABEL[String(e.node)] ?? String(e.node)}
            {err && <span className="tool">{String(e.event)}: {String(e.reason ?? e.error ?? "")}</span>}
            {!err && e.latency_s != null && <span className="tool">{Number(e.latency_s).toFixed(2)}s</span>}
          </li>
        );
      })}
    </ol>
  );
}
