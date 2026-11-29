"""Write FastAPI's OpenAPI schema to apps/web/openapi.json (input to the generated TS client)."""
import json
from pathlib import Path

from apps.api.main import app

out = Path(__file__).resolve().parents[1] / "apps" / "web" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=2) + "\n")
print(f"wrote {out.relative_to(out.parents[2])} ({len(app.openapi()['paths'])} paths)")
