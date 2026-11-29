"""Test environment: offline models, throwaway databases, GigSim in-process (no network)."""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="gigbid-test-")
os.environ.setdefault("GIGBID_PROFILE", "fake")
os.environ.setdefault("GIGBID_EMBED_BACKEND", "hash")
os.environ.setdefault("GIGBID_RERANK_BACKEND", "lexical")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmp}/gigbid.sqlite"
os.environ["PORTFOLIO_STORE"] = f"{_tmp}/portfolio"
os.environ["GIGSIM_DB"] = f"{_tmp}/gigsim.sqlite"
os.environ.setdefault("GIGSIM_ERROR_RATE", "0")
os.environ.setdefault("GIGSIM_RATE_PER_MIN", "100000")
os.environ.setdefault("GIGSIM_BURST", "100000")
os.environ.setdefault("MARKETPLACE_RATE_PER_MIN", "100000")
os.environ["CHECKPOINT_URL"] = f"sqlite:///{_tmp}/checkpoints.sqlite"
os.environ["GIGBID_TMP"] = _tmp
os.environ.setdefault("TASK_BACKEND", "inline")
