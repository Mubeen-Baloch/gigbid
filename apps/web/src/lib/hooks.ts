import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getToken } from "./api/client";

/** Load data, optionally re-polling. Returns {data, error, loading, reload}. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = [], pollMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const reload = useCallback(async () => {
    try {
      setData(await fnRef.current());
      setError(null);
    } catch (e) {
      setError(e as Error);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    setLoading(true);
    void reload();
    if (!pollMs) return;
    const id = setInterval(() => void reload(), pollMs);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, error, loading, reload, setData };
}

export type RunEvent = { id: number; kind: string; node?: string; event?: string; tool?: string; status?: string; ts: number; [k: string]: unknown };

/** Live run events over SSE; replays from the start, so a refresh shows the whole run. */
export function useRunEvents(threadId: string | undefined) {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    if (!threadId) return;
    setEvents([]);
    const es = new EventSource(`/api/runs/${encodeURIComponent(threadId)}/events?token=${encodeURIComponent(getToken() ?? "")}`);
    const onMsg = (ev: MessageEvent) => {
      try {
        const d = JSON.parse(ev.data);
        setEvents((xs) => (xs.some((x) => x.id === Number(ev.lastEventId)) ? xs : [...xs, { ...d, id: Number(ev.lastEventId) }]));
      } catch {
        /* ignore malformed event */
      }
    };
    for (const k of ["node", "tool", "update", "interrupt", "run", "custom", "scout"]) es.addEventListener(k, onMsg);
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false);
    return () => es.close();
  }, [threadId]);
  return { events, connected };
}
