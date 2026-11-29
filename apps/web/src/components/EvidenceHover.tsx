import { useState } from "react";
import { cleanSnippet, humanTitle } from "../lib/format";

export type EvidenceRef = { id: string; type: string; title?: string; source?: string; snippet?: string; outcome?: string | null };
export type Claim = { sentence: string; evidence_ids: string[]; status: "supported" | "partial" | "unsupported" | "unchecked" };

const STATUS_TEXT = { supported: "Supported by", partial: "Partly supported by", unsupported: "Not supported by your portfolio", unchecked: "" };

function splitSentences(text: string): string[] {
  return text.match(/[^.!?]+[.!?]+(\s+|$)|[^.!?]+$/g) ?? [text];
}

/** Renders a proposal with each claim highlighted; hovering or focusing a claim shows its evidence. */
export function EvidenceHover({ text, claims, evidence }: { text: string; claims: Claim[]; evidence: EvidenceRef[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const byId = new Map(evidence.map((e, i) => [e.id, { ...e, n: i + 1 }]));
  const norm = (s: string) => s.replace(/\s+/g, " ").trim();
  return (
    <p className="letter" data-testid="letter">
      {splitSentences(text).map((s, i) => {
        const claim = claims.find((c) => norm(c.sentence) === norm(s));
        const cites = [...s.matchAll(/\[E(\d+)\]/g)].map((m) => evidence[Number(m[1]) - 1]).filter(Boolean);
        const clean = s.replace(/\s*\[E\d+\]/g, "");
        if (!claim) return <span key={i}>{clean}</span>;
        const ev = [...cites, ...claim.evidence_ids.map((id) => byId.get(id)).filter(Boolean)] as (EvidenceRef & { n?: number })[];
        const uniq = ev.filter((e, j) => ev.findIndex((x) => x.id === e.id) === j);
        return (
          <span key={i} className={`claim ${claim.status}`} tabIndex={0} data-testid="claim" data-status={claim.status}
            onMouseEnter={() => setOpen(i)} onMouseLeave={() => setOpen(null)} onFocus={() => setOpen(i)} onBlur={() => setOpen(null)}
            aria-describedby={open === i ? `pop-${i}` : undefined}>
            {clean.trimEnd()}
            {uniq.map((e) => <span key={e.id} className="cite">{byId.get(e.id)?.n ?? ""}</span>)}{" "}
            {open === i && (
              <span className="pop" role="tooltip" id={`pop-${i}`}>
                <strong>{STATUS_TEXT[claim.status]}</strong>
                {uniq.length === 0 && <span style={{ display: "block" }}>No portfolio item backs this sentence.</span>}
                {uniq.map((e) => (
                  <span key={e.id} style={{ display: "block", marginTop: 6 }}>
                    {humanTitle(e.title) || e.id} ({e.type.replace("_", " ")}{e.outcome ? `, ${e.outcome}` : ""}): {cleanSnippet(e.snippet)}
                    <span className="src">{e.source}</span>
                  </span>
                ))}
              </span>
            )}
          </span>
        );
      })}
    </p>
  );
}
