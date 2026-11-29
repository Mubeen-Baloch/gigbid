export const money = (n?: number | null, unit = "") => (n == null ? "—" : `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}${unit}`);
export const pct = (n?: number | null) => (n == null ? "—" : `${Math.round(n * 100)}%`);
export const ago = (ts?: number | null) => {
  if (!ts) return "";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
};
export const budget = (b?: { type?: string; min?: number; max?: number } | null) =>
  !b ? "—" : b.type === "hourly" ? `$${b.min}–${b.max}/h` : `$${b.min?.toLocaleString()}–${b.max?.toLocaleString()} fixed`;
export const STATUS_LABEL: Record<string, string> = {
  queued: "Queued", analysing: "Analysing", awaiting_approval: "Needs your approval", skipped: "Skipped", watch: "Watching",
  submitted: "Submitted", rejected: "Rejected", needs_attention: "Needs attention", dead_letter: "Failed",
  degraded_queued: "Waiting for marketplace", confirm_on_marketplace: "Confirm on Upwork", duplicate: "Duplicate",
};

/** "fintech-document-q-a-assistant" -> "Fintech document Q&A assistant" */
export const humanTitle = (t?: string | null) => {
  if (!t) return "";
  if (!t.includes("-") || t.includes(" ")) return t;
  const s = t.replace(/-q-a-/g, " Q&A ").replace(/-a-b-/g, " A/B ").replace(/-/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
};
/** Strip markdown and code-fence syntax from a retrieved snippet for display. */
export const cleanSnippet = (s?: string | null, n = 220) =>
  (s ?? "").replace(/```[\s\S]*?```/g, (m) => m.replace(/```/g, "").replace(/\n/g, ", ")).replace(/^#+\s*/gm, "")
    .replace(/\*\*/g, "").replace(/\s*\n+\s*/g, " ").replace(/\s{2,}/g, " ").trim().slice(0, n);
export const weeks = (n?: number | null) => (n ? `${n} week${n === 1 ? "" : "s"}` : "Not stated");
