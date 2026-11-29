"""Loaders for persona corpora and user uploads. Every item carries full metadata."""
from __future__ import annotations

import io
import json
import os
import re
import sys
from pathlib import Path

import yaml

from rag.models import Item

ROOT = Path(__file__).resolve().parents[2]
_installed = Path(sys.prefix) / "gigbid_data" / "personas"
_site = Path(__file__).resolve().parents[2] / "gigbid_data" / "personas"
PERSONA_DIR = Path(os.getenv("PORTFOLIO_PERSONAS_DIR") or next(
    (p for p in (ROOT / "data" / "personas", _site, _installed) if p.exists()), ROOT / "data" / "personas"))


def _front_matter(text: str) -> tuple[dict, str]:
    if text.startswith("---"):
        _, fm, body = text.split("---", 2)
        data = yaml.load(fm, Loader=yaml.BaseLoader) or {}  # keep dates as strings
        if isinstance(data.get("skills"), str):
            data["skills"] = [x.strip() for x in data["skills"].strip("[]").split(",") if x.strip()]
        return data, body.strip()
    return {}, text


def _projects(pdir: Path) -> dict[str, dict]:
    f = pdir / "projects.json"
    return {p["id"]: p for p in json.loads(f.read_text())} if f.exists() else {}


def _rel(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def load_persona(persona: str, base: Path = PERSONA_DIR) -> list[Item]:
    pdir = base / persona
    projects = _projects(pdir)
    by_slug = {_slug(p["title"]): p for p in projects.values()}
    items: list[Item] = []

    cv = pdir / "cv.md"
    if cv.exists():
        items.append(Item(id=f"cv:{persona}", persona=persona, type="cv", source=_rel(cv),
                          title="CV", text=cv.read_text()))
    cv_pdf = pdir / "cv.pdf"
    if cv_pdf.exists():
        items.append(Item(id=f"cv:{persona}:pdf", persona=persona, type="cv", source=_rel(cv_pdf),
                          title="CV (PDF)", text=pdf_text(cv_pdf.read_bytes())))

    for f in sorted((pdir / "case_studies").glob("*.md")):
        fm, body = _front_matter(f.read_text())
        proj = projects.get(fm.get("project"), {})
        items.append(Item(id=fm["id"], persona=persona, type="case_study", source=_rel(f),
                          title=fm.get("title", f.stem), project=fm.get("project"), skills=fm.get("skills") or [],
                          date=fm.get("date"), client_industry=fm.get("client_industry") or proj.get("industry"),
                          text=body))

    for rdir in sorted(p for p in (pdir / "repos").glob("*") if p.is_dir()):
        proj = by_slug.get(rdir.name, {})
        readme = rdir / "README.md"
        if readme.exists():
            items.append(Item(id=f"readme:{persona}:{rdir.name}", persona=persona, type="readme",
                              source=_rel(readme), title=rdir.name, project=proj.get("id"),
                              date=proj.get("date"), client_industry=proj.get("industry"), text=readme.read_text()))
        code = "\n\n".join(f"# file: {c.name}\n{c.read_text()}" for c in sorted(rdir.iterdir())
                           if c.suffix in {".py", ".ts", ".tsx", ".js", ".sql"})
        if code:
            items.append(Item(id=f"code:{persona}:{rdir.name}", persona=persona, type="code",
                              source=_rel(rdir), title=f"{rdir.name} (code)", project=proj.get("id"),
                              date=proj.get("date"), client_industry=proj.get("industry"), text=code))

    for name, typ in (("reviews.jsonl", "review"), ("proposals.jsonl", "proposal")):
        f = pdir / name
        if not f.exists():
            continue
        for line in f.read_text().splitlines():
            r = json.loads(line)
            proj = projects.get(r.get("project"), {})
            items.append(Item(id=r["id"], persona=persona, type=typ, source=f"{_rel(f)}#{r['id']}",
                              title=proj.get("title", ""), project=r.get("project"), date=r.get("date"),
                              client_industry=r.get("client_industry"), outcome=r.get("outcome"), text=r["text"]))
    return items


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)


def load_upload(persona: str, filename: str, data: bytes, *, item_type: str = "upload", title: str = "",
                skills: list[str] | None = None, outcome: str | None = None, upload_id: str) -> Item:
    """A file the user adds in the UI (CV PDF, case study markdown, past proposal...)."""
    text = pdf_text(data) if filename.lower().endswith(".pdf") else data.decode("utf-8", errors="replace")
    fm, body = _front_matter(text)
    return Item(id=f"upload:{persona}:{upload_id}", persona=persona, type=item_type if item_type in
                {"cv", "case_study", "readme", "code", "review", "proposal"} else "upload",
                source=f"upload/{filename}", title=title or fm.get("title") or filename,
                project=fm.get("project"), skills=skills or fm.get("skills") or [], date=fm.get("date"),
                client_industry=fm.get("client_industry"), outcome=outcome, text=body)
