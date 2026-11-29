import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, call } from "../../lib/api/client";
import { useAuth } from "../../lib/auth";

const PERSONAS = [
  { id: "ai_ml_engineer", name: "AI/ML engineer", desc: "RAG, LLM agents, PyTorch, FastAPI. 16 case studies, 150 past proposals." },
  { id: "fullstack_web", name: "Full-stack web developer", desc: "React, Next.js, Node, Postgres, Stripe. 16 case studies, 150 past proposals." },
  { id: "data_analyst", name: "Data analyst", desc: "SQL, dbt, Power BI, Tableau. 16 case studies, 150 past proposals." },
] as const;
type PersonaId = (typeof PERSONAS)[number]["id"];

export default function OnboardingPage() {
  const { refresh } = useAuth();
  const nav = useNavigate();
  const [persona, setPersona] = useState<PersonaId>("ai_ml_engineer");
  const [floor, setFloor] = useState(35);
  const [target, setTarget] = useState(55);
  const [weekly, setWeekly] = useState(80);
  const [skills, setSkills] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await call(api.POST("/api/auth/onboarding", { body: { persona, connect_gigsim: true, settings: {
        hourly_floor: floor, hourly_target: target, weekly_connects_budget: weekly, autonomy: "suggest", marketplace: "gigsim",
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, filters: {},
        saved_searches: [{ name: "Main search", query: "", skills: skills.split(",").map((s) => s.trim()).filter(Boolean), category: null }],
      } } }));
      if (file) {
        const fd = new FormData();
        fd.append("file", file);
        fd.append("item_type", "case_study");
        await fetch("/api/portfolio", { method: "POST", body: fd, headers: { Authorization: `Bearer ${localStorage.getItem("gigbid.token")}` } });
      }
      await refresh();
      await call(api.POST("/api/jobs/scout"));
      nav("/inbox");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <form className="sheet form" onSubmit={submit} style={{ width: "min(640px, 100%)" }}>
        <div>
          <h1>Set up your desk</h1>
          <p className="muted">Pick whose portfolio GigBid works from, then set the rates and budget it must respect.</p>
        </div>
        <fieldset className="persona" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend style={{ fontWeight: 700, marginBottom: 6 }}>Portfolio</legend>
          {PERSONAS.map((p) => (
            <label key={p.id}>
              <input type="radio" name="persona" value={p.id} checked={persona === p.id} onChange={() => setPersona(p.id)} />
              <span><b>{p.name}</b><br /><span className="muted">{p.desc}</span></span>
            </label>
          ))}
        </fieldset>
        <label>Add your own work (optional)<span className="hint">A case study or CV as PDF or Markdown. You can add more later in Settings.</span>
          <input type="file" accept=".pdf,.md,.markdown,.txt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        <div className="field-row">
          <label>Lowest hourly rate ($)<input type="number" min={1} value={floor} onChange={(e) => setFloor(Number(e.target.value))} /></label>
          <label>Usual hourly rate ($)<input type="number" min={1} value={target} onChange={(e) => setTarget(Number(e.target.value))} /></label>
          <label>Weekly Connects budget<input type="number" min={0} value={weekly} onChange={(e) => setWeekly(Number(e.target.value))} /></label>
        </div>
        <label>Skills to search for<span className="hint">Comma-separated. Leave empty to see every new job.</span>
          <input value={skills} onChange={(e) => setSkills(e.target.value)} placeholder="RAG, FastAPI, LangGraph" />
        </label>
        <p className="muted">Marketplace: GigSim (the simulator). Connect Upwork later in Settings.</p>
        {error && <p className="error-text" role="alert">{error}</p>}
        <button className="primary" disabled={busy} type="submit">{busy ? "Setting up…" : "Start finding jobs"}</button>
      </form>
    </div>
  );
}
