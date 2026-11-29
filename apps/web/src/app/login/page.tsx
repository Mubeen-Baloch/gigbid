import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { api, call } from "../../lib/api/client";
import { useAuth } from "../../lib/auth";

export default function LoginPage() {
  const { user, signIn } = useAuth();
  const nav = useNavigate();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to={user.onboarded ? "/inbox" : "/onboarding"} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = mode === "login"
        ? await call(api.POST("/api/auth/login", { body: { email, password } }))
        : await call(api.POST("/api/auth/register", { body: { email, password, name: "" } }));
      signIn(res.token, res.user);
      nav(res.user.onboarded ? "/inbox" : "/onboarding");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <form className="sheet form" onSubmit={submit} aria-labelledby="auth-title">
        <div>
          <h1 id="auth-title">{mode === "login" ? "Sign in to GigBid" : "Create your account"}</h1>
          <p className="muted">GigBid finds jobs, checks them, and drafts proposals from your real work. Nothing is sent until you approve it.</p>
        </div>
        <label>Email<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label>Password<input type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={8} required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        {error && <p className="error-text" role="alert">{error}</p>}
        <button className="primary" type="submit" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</button>
        <button type="button" className="linklike" onClick={() => setMode(mode === "login" ? "register" : "login")}>
          {mode === "login" ? "New here? Create an account" : "Already have an account? Sign in"}
        </button>
      </form>
    </div>
  );
}
