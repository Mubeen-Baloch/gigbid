import type { ReactNode } from "react";
import { ApiError } from "../lib/api/client";

export function Loading({ lines = 3 }: { lines?: number }) {
  return (
    <div aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => <div key={i} className="skeleton" style={{ width: `${90 - i * 15}%` }} />)}
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="state">
      <h3>{title}</h3>
      {children && <p className="muted">{children}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: Error; retry?: () => void }) {
  const degraded = error instanceof ApiError && error.degraded;
  return (
    <div className="state" role="alert">
      <h3>{degraded ? "The marketplace isn't responding" : "This didn't load"}</h3>
      <p className="muted">{degraded ? "Your work is queued and will continue when the marketplace is back." : error.message}</p>
      {retry && <button onClick={retry}>Try again</button>}
    </div>
  );
}
