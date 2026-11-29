import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, call } from "../../lib/api/client";
import { ago } from "../../lib/format";
import { useLoad } from "../../lib/hooks";
import { ApprovalPanel } from "../../components/ApprovalPanel";
import { Empty, ErrorState, Loading } from "../../components/States";

/* eslint-disable @typescript-eslint/no-explicit-any */
const INTENT: Record<string, string> = { question: "Question", negotiation: "Negotiation", interview_request: "Interview request", scam_signal: "Scam warning", other: "Other" };

function Thread({ id }: { id: string }) {
  const { data, error, loading, reload } = useLoad(() => call(api.GET("/api/messages/threads/{thread_id}", { params: { path: { thread_id: id } } })) as Promise<any>, [id], 4000);
  const [text, setText] = useState("");
  const [slot, setSlot] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const it = data?.interrupt;
  useEffect(() => { if (it) { setText(it.reply.body); setSlot(it.slots?.[0] ?? null); } }, [it?.reply?.body]);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorState error={error} retry={reload} />;
  const decide = async (body: any) => {
    setBusy(true);
    try { await call(api.POST("/api/messages/threads/{thread_id}/decision", { params: { path: { thread_id: id } }, body })); setTimeout(reload, 800); }
    finally { setBusy(false); }
  };
  const draft = async () => { await call(api.POST("/api/messages/threads/{thread_id}/draft", { params: { path: { thread_id: id } } })); setTimeout(reload, 1000); };
  return (
    <section className="sheet" aria-label="Conversation">
      {data!.messages.map((m: any) => <div key={m.id} className={`bubble ${m.sender}`}><small className="muted">{m.sender === "client" ? "Client" : "You"}</small><br />{m.body}</div>)}
      {it ? (
        <>
          {it.intent.intent === "scam_signal" && <div className="banner flag">This message asks to move off the platform or pay outside it. The suggested reply keeps things on-platform.</div>}
          <h3 style={{ marginTop: 16 }}>Suggested reply <small className="muted">{INTENT[it.intent.intent]}</small></h3>
          <label><span className="visually-hidden">Reply</span><textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} data-testid="reply" /></label>
          {it.slots?.length > 0 && (
            <fieldset className="slots" style={{ border: 0, padding: 0, marginTop: 10 }}>
              <legend className="muted">Hold one of these on your calendar (tentative)</legend>
              {it.slots.map((s: any) => (
                <label key={s.start}><input type="radio" name="slot" checked={slot?.start === s.start} onChange={() => setSlot(s)} />{new Date(s.start).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}</label>
              ))}
            </fieldset>
          )}
          <ApprovalPanel kind="message" preview={it.preview} blocked={!!it.blocked} blockReason={it.compliance?.block_reason} editing={false}
            dirty={text !== it.reply.body} busy={busy} onApprove={() => decide({ action: "approve", slot })}
            onSaveEdit={() => decide({ action: "edit", edited_text: text })} onReject={(reason) => decide({ action: "reject", reason })} />
        </>
      ) : data!.values?.status === "sent" ? <p className="muted">Reply sent.</p> : <button onClick={draft}>Draft a reply</button>}
    </section>
  );
}

export default function MessagesPage() {
  const { id } = useParams();
  const { data, error, loading, reload } = useLoad(() => call(api.GET("/api/messages/threads")), [], 6000);
  const sync = async () => { await call(api.POST("/api/messages/sync")); setTimeout(reload, 1500); };
  return (
    <>
      <div className="page-head"><div><h1>Messages</h1><p>Client replies with a suggested answer. You approve every message before it goes out.</p></div><button onClick={sync}>Check for replies</button></div>
      {loading && !data ? <Loading /> : error ? <ErrorState error={error} retry={reload} /> : !data?.length ? (
        <Empty title="No client replies yet">When a client answers one of your proposals, the thread shows up here with a drafted reply.</Empty>
      ) : (
        <div className="split">
          <ul className="threads">
            {data.map((t) => (
              <li key={t.thread_id}><Link to={`/messages/${t.thread_id}`} className={t.thread_id === id ? "active" : ""}>
                <b>{INTENT[t.intent ?? ""] ?? "New reply"}</b> <small className="muted">{ago(t.updated_at)}</small><br /><small>{t.last_message.slice(0, 90)}</small>
              </Link></li>
            ))}
          </ul>
          {id ? <Thread id={id} /> : <Empty title="Pick a conversation">Choose a thread on the left to read it and review the suggested reply.</Empty>}
        </div>
      )}
    </>
  );
}
