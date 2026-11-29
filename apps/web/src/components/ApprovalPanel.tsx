import { useState } from "react";
import { money } from "../lib/format";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Props = {
  preview: any; price?: any; blocked: boolean; blockReason?: string | null; editing: boolean; dirty: boolean; busy: boolean;
  onApprove: (connects: number) => void; onSaveEdit: () => void; onReject: (reason: string) => void; kind?: "proposal" | "message";
};

const REASONS = ["Price is wrong", "Not a good fit", "Claims need work", "Client looks risky", "Too generic"];

export function ApprovalPanel(p: Props) {
  const [showPreview, setShowPreview] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const connects = p.preview?.connects_cost ?? 0;
  return (
    <>
      <div className="approvebar" role="region" aria-label="Approval">
        <div className="cost">
          {p.kind !== "message" && <span>Bid <b>{money(p.price?.amount, p.price?.budget_type === "hourly" ? "/h" : "")}</b></span>}
          {p.kind !== "message" && <span>Spends <b>{connects}</b> Connects</span>}
          <button className="linklike" onClick={() => setShowPreview(true)}>Preview exactly what will be sent</button>
        </div>
        <div className="actions">
          {p.blocked && !p.dirty && <span className="error-text" role="status">Blocked: {p.blockReason}. Edit the draft to continue.</span>}
          <button className="danger" onClick={() => setRejecting(true)} disabled={p.busy}>Reject</button>
          {p.dirty ? (
            <button className="ink" onClick={p.onSaveEdit} disabled={p.busy}>Save edit and re-check</button>
          ) : (
            <button className="primary" onClick={() => p.onApprove(connects)} disabled={p.busy || p.blocked || p.editing}>
              {p.kind === "message" ? "Approve and send" : `Approve and submit (${connects} Connects)`}
            </button>
          )}
        </div>
      </div>
      {showPreview && (
        <div className="dialog-backdrop" onClick={() => setShowPreview(false)}>
          <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="pv-h" onClick={(e) => e.stopPropagation()}>
            <h2 id="pv-h">Dry run: what the marketplace will receive</h2>
            <p className="muted">Marketplace: {p.preview?.marketplace}. {p.kind !== "message" && `Cost: ${connects} Connects.`} Nothing has been sent.</p>
            <pre className="preview" data-testid="dry-run">{p.preview?.preview?.cover_letter ?? p.preview?.preview?.body}</pre>
            {p.preview?.preview?.screening_answers?.length > 0 && <pre className="preview">{p.preview.preview.screening_answers.join("\n\n")}</pre>}
            <button onClick={() => setShowPreview(false)} autoFocus>Close</button>
          </div>
        </div>
      )}
      {rejecting && (
        <div className="dialog-backdrop" onClick={() => setRejecting(false)}>
          <form className="dialog" role="dialog" aria-modal="true" aria-labelledby="rj-h" onClick={(e) => e.stopPropagation()}
            onSubmit={(e) => { e.preventDefault(); if (reason.trim()) p.onReject(reason.trim()); }}>
            <h2 id="rj-h">Why are you rejecting this?</h2>
            <p className="muted">Your reason is shown in Analytics so you can see what GigBid gets wrong most often.</p>
            <div className="tags">{REASONS.map((r) => <button type="button" key={r} className="tag" onClick={() => setReason(r)}>{r}</button>)}</div>
            <label>Reason<textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} required autoFocus /></label>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="submit" className="danger" disabled={!reason.trim()}>Reject draft</button>
              <button type="button" onClick={() => setRejecting(false)}>Keep it</button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
