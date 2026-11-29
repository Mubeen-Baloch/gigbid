"""Per-node model routing with fallbacks and usage/cost accounting.

Every node names itself; its model comes from config (profiles.<profile>.nodes.<node>).
Chain on failure: primary model -> profile fallback model (cheap nodes) -> the node's
deterministic baseline. Profile `fake` goes straight to the baseline, which is how tests,
CI and offline development run without any API.
"""
from __future__ import annotations

import os
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any, TypeVar

from pydantic import BaseModel

from agent import prompting, settings
from agent.observability import mask_pii, tracer

T = TypeVar("T", bound=BaseModel)
CHEAP = {"scout", "risk", "intent", "compliance", "analyst", "matcher", "pricing", "verifier", "hyde"}


def _split(model: str) -> tuple[str, str]:
    provider, _, name = model.partition(":")
    return provider, name


@lru_cache(maxsize=32)
def _chat(model: str, temperature: float):
    from langchain_openai import ChatOpenAI
    provider, name = _split(model)
    p = settings.get("providers")[provider]
    key = os.getenv(p["api_key_env"]) if p.get("api_key_env") else "ollama"
    if not key:
        raise RuntimeError(f"{p['api_key_env']} is not set for model {model}")
    return ChatOpenAI(model=name, base_url=p["base_url"], api_key=key, temperature=temperature, timeout=45,
                      max_retries=1)


def cost_usd(model: str, tin: int, tout: int) -> float:
    pin, pout = (settings.get("prices") or {}).get(model, [0, 0])
    return round((tin * pin + tout * pout) / 1e6, 6)


def _usage(node: str, model: str, version: str, t0: float, tin: int, tout: int, fallback: str | None) -> dict:
    return {"node": node, "model": model, "prompt": version, "input_tokens": tin, "output_tokens": tout,
            "usd": cost_usd(model, tin, tout), "latency_s": round(time.perf_counter() - t0, 4), "fallback": fallback}


async def _invoke(model_cfg: dict, system: str, user: str, schema: type[BaseModel] | None):
    llm = _chat(model_cfg["model"], float(model_cfg.get("temperature", 0.2)))
    msgs = [("system", system), ("human", user)]
    if schema is None:
        msg = await llm.ainvoke(msgs)
        return msg.content, msg.usage_metadata or {}
    out = await llm.with_structured_output(schema, method="function_calling", include_raw=True).ainvoke(msgs)
    if out.get("parsing_error") or out.get("parsed") is None:
        raise ValueError(f"structured output failed: {out.get('parsing_error')}")
    return out["parsed"], out["raw"].usage_metadata or {}


async def call(node: str, prompt: str, vars: dict[str, Any], *, schema: type[T] | None = None,
               baseline: Callable[[], Any] | None = None) -> tuple[Any, dict]:
    system, user, version = prompting.render(prompt, **vars)
    primary = settings.node_model(node)
    chain = [primary]
    if node in CHEAP:
        chain.append(settings.fallback_model())
    t0 = time.perf_counter()
    errors: list[str] = []
    with tracer().start_as_current_span(f"llm.{node}") as span:
        span.set_attribute("gigbid.node", node)
        span.set_attribute("gigbid.prompt", version)
        for i, cfg in enumerate(chain):
            if _split(cfg["model"])[0] == "fake":
                break
            try:
                result, u = await _invoke(cfg, system, user, schema)
                tin, tout = int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0))
                usage = _usage(node, cfg["model"], version, t0, tin, tout, "fallback_model" if i else None)
                span.set_attributes({"llm.model": cfg["model"], "llm.input_tokens": tin, "llm.output_tokens": tout,
                                     "llm.usd": usage["usd"]})
                return result, usage
            except Exception as e:  # noqa: BLE001 - any provider failure falls through the chain
                errors.append(f"{cfg['model']}: {mask_pii(str(e))[:200]}")
        if baseline is None:
            raise RuntimeError(f"all models failed for {node}: {errors}")
        result = baseline()
        tin = (len(system) + len(user)) // 4
        tout = len(result.model_dump_json() if isinstance(result, BaseModel) else str(result)) // 4
        model = "fake:rules" if not errors else "baseline"
        usage = _usage(node, model, version, t0, tin, tout, "baseline" if errors else None)
        usage["estimated_tokens"] = True
        if errors:
            usage["errors"] = errors
        span.set_attributes({"llm.model": model, "llm.input_tokens": tin, "llm.output_tokens": tout})
        return result, usage
