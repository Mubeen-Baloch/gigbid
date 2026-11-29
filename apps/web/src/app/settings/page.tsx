import { useEffect, useState, type FormEvent } from "react";
import { api, call, getToken, type Schemas } from "../../lib/api/client";
import { useLoad } from "../../lib/hooks";
import { ErrorState, Loading } from "../../components/States";

/* eslint-disable @typescript-eslint/no-explicit-any */
export default function SettingsPage() {
  const s = useLoad(() => call(api.GET("/api/settings")), []);
  const accounts = useLoad(() => call(api.GET("/api/auth/accounts")), []);
  const memory = useLoad(() => call(api.GET("/api/memory")), []);
  const items = useLoad(() => call(api.GET("/api/portfolio")), []);
  const [form, setForm] = useState<Schemas["SettingsModel"] | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  useEffect(() => { if (s.data) setForm(s.data); }, [s.data]);
  if (s.loading && !form) return <Loading lines={8} />;
  if (s.error) return <ErrorState error={s.error} retry={s.reload} />;
  if (!form) return null;

  const save = async (e: FormEvent) => { e.preventDefault(); await call(api.PUT("/api/settings", { body: form })); setSaved("Settings saved."); };
  const forget = async (kind: string, key: string) => { memory.setData(await call(api.DELETE("/api/memory/{kind}/{key}", { params: { path: { kind, key } } }))); };
  const connectUpwork = async () => {
    try { const r: any = await call(api.GET("/api/auth/upwork/start")); window.location.href = r.authorize_url; }
    catch (e) { setSaved((e as Error).message); }
  };
  const upload = async (file: File) => {
    const fd = new FormData(); fd.append("file", file); fd.append("item_type", "case_study");
    const r = await fetch("/api/portfolio", { method: "POST", body: fd, headers: { Authorization: `Bearer ${getToken()}` } });
    setSaved(r.ok ? `Added ${file.name}. It is searchable on the next analysis.` : `Upload failed (${r.status}).`);
    items.reload();
  };
  const search = form.saved_searches[0] ?? { name: "Main search", query: "", skills: [], category: null };

  return (
    <>
      <div className="page-head"><div><h1>Settings</h1><p>How far GigBid may act on its own, what it spends, and what it has learned from you.</p></div></div>
      {saved && <div className="banner degraded" role="status">{saved}</div>}
      <div className="two-col">
        <div>
          <form className="sheet form" onSubmit={save} aria-labelledby="st-h">
            <h2 id="st-h">Autonomy, rates and budgets</h2>
            <label>Autonomy
              <select value={form.autonomy} onChange={(e) => setForm({ ...form, autonomy: e.target.value as any })}>
                <option value="suggest">Suggest only: I review every job</option>
                <option value="auto_skip">Skip low-fit jobs for me</option>
              </select>
              <span className="hint">GigBid never sends a proposal or message without your approval, at any setting.</span>
            </label>
            <div className="field-row">
              <label>Lowest hourly rate ($)<input type="number" value={form.hourly_floor} onChange={(e) => setForm({ ...form, hourly_floor: Number(e.target.value) })} /></label>
              <label>Usual hourly rate ($)<input type="number" value={form.hourly_target} onChange={(e) => setForm({ ...form, hourly_target: Number(e.target.value) })} /></label>
              <label>Weekly Connects budget<input type="number" value={form.weekly_connects_budget} onChange={(e) => setForm({ ...form, weekly_connects_budget: Number(e.target.value) })} /></label>
            </div>
            <label>Saved search: keywords<input value={search.query} onChange={(e) => setForm({ ...form, saved_searches: [{ ...search, query: e.target.value }] })} /></label>
            <label>Saved search: skills<input value={search.skills.join(", ")} onChange={(e) => setForm({ ...form, saved_searches: [{ ...search, skills: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) }] })} /></label>
            <button className="primary" type="submit">Save settings</button>
          </form>
          <section className="sheet" aria-labelledby="mem-h">
            <h2 id="mem-h">What GigBid has learned</h2>
            <p className="muted">A rule is learned only after you make the same kind of edit in 3 of your last 5 drafts. Delete anything you don't want kept; it won't be re-learned silently.</p>
            {memory.loading && !memory.data ? <Loading /> : (
              <>
                <h3>Writing style</h3>
                {!memory.data?.style.length ? <p className="muted">Nothing yet.</p> : (
                  <ul data-testid="style-memory">{memory.data.style.map((m: any) => (
                    <li key={m.key}>{m.rule} <small className="muted">(seen in {m.support} of {m.window} edits)</small> <button className="linklike" onClick={() => forget("style", m.key)}>Delete</button></li>
                  ))}</ul>
                )}
                <h3>What works by category</h3>
                {!memory.data?.outcome.length ? <p className="muted">Needs at least 5 outcomes in a category.</p> : (
                  <ul>{memory.data.outcome.map((m: any) => (
                    <li key={m.key}><b>{m.key.replace(/_/g, " ")}</b>: {Math.round(m.reply_rate * 100)}% replies from {m.n}. {m.hints.join(" ")} <button className="linklike" onClick={() => forget("outcome", m.key)}>Delete</button></li>
                  ))}</ul>
                )}
              </>
            )}
          </section>
        </div>
        <aside>
          <section className="sheet"><h2>Connected accounts</h2>
            <ul>{accounts.data?.map((a) => <li key={a.provider}>{a.provider === "gigsim" ? "GigSim (simulator)" : a.provider === "upwork" ? "Upwork" : "GitHub"}: {a.connected ? "connected" : "not connected"}</li>)}</ul>
            <button onClick={connectUpwork}>Connect Upwork</button>
            <p className="muted" style={{ marginTop: 8 }}>Upwork uses its official MCP server. Drafts are confirmed by you on Upwork; GigBid never scrapes or automates the site.</p>
          </section>
          <section className="sheet"><h2>Portfolio</h2>
            <label>Add a case study, CV or past proposal<input type="file" accept=".pdf,.md,.markdown,.txt" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} /></label>
            <p className="muted">{items.data?.length ?? 0} items indexed.</p>
            <ul style={{ maxHeight: 260, overflow: "auto" }}>{items.data?.filter((i) => i.type !== "proposal").slice(0, 40).map((i) => <li key={i.id}><small>{i.title || i.id} ({i.type.replace("_", " ")})</small></li>)}</ul>
          </section>
        </aside>
      </div>
    </>
  );
}
