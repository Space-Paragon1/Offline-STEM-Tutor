"""MkDocs hooks: write the API reference, and point links to source files at GitHub."""

from __future__ import annotations

import os
import re
from typing import Any

from mkdocs.structure.files import File, Files

_SOURCE_LINK_RE = re.compile(r"\]\(\.\./([^)]+)\)")


def on_files(files: Files, config: Any) -> Files:
    files.append(File.generated(config, "api.md", content=api_reference()))
    return files


def on_page_markdown(markdown: str, config: Any, **_: Any) -> str:
    """Make links to source files work, and fill in the release to download.

    ``../backend/x.py`` works on GitHub, but the site only has the docs folder.
    """
    markdown = _SOURCE_LINK_RE.sub(rf"]({config.repo_url}/blob/NASA/\1)", markdown)
    release = os.environ.get("RELEASE_TAG", "").removeprefix("v") or config.extra["release"]
    download = f"{config.repo_url}/releases/download/v{release}"
    return markdown.replace("{{ release }}", release).replace("{{ download }}", download)


def _type(schema: dict[str, Any]) -> str:
    if ref := schema.get("$ref"):
        name = ref.rsplit("/", 1)[-1]
        return f"[{name}](#{name.lower()})"
    if options := schema.get("anyOf"):
        return " or ".join(_type(o) for o in options)
    if values := schema.get("enum"):
        return ", ".join(f"`{v}`" for v in values)
    if schema.get("type") == "array":
        return f"list of {_type(schema.get('items', {}))}"
    return str(schema.get("type", "any"))


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _body(content: dict[str, Any]) -> str:
    return " or ".join(
        f"{_type(c.get('schema', {}))} (`{media}`)" for media, c in content.items()
    )


def api_reference() -> str:
    """Markdown for every route and model, from the schema FastAPI generates."""
    from stem_tutor.api.app import create_app
    from stem_tutor.config import Settings

    schema = create_app(Settings(llm_provider="fake", ui_dir=None)).openapi()
    out = [
        "# HTTP API",
        "",
        f"Generated from version {schema['info']['version']}. A running server has an "
        "interactive version at `/docs`.",
        "",
        "The server listens on `http://127.0.0.1:8123` and has no login. In "
        "[classroom mode](CLASSROOM.md) many of these routes are refused.",
    ]
    groups: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}
    for path, methods in schema["paths"].items():
        for method, op in methods.items():
            groups.setdefault(op["tags"][0], []).append((method.upper(), path, op))
    for tag, routes in groups.items():
        out += ["", f"## {tag.capitalize()}"]
        for method, path, op in routes:
            out += ["", f"### `{method} {path}`", "", op.get("description") or op["summary"]]
            if params := op.get("parameters"):
                out += ["", "| Parameter | In | Type |", "|---|---|---|"]
                out += [f"| `{p['name']}` | {p['in']} | {_type(p['schema'])} |" for p in params]
            if body := op.get("requestBody"):
                out += ["", f"**Body:** {_body(body['content'])}"]
            for code, response in op["responses"].items():
                if code.startswith("2"):
                    returned = _body(response.get("content", {})) or "nothing"
                    out += ["", f"**Returns {code}:** {returned}"]
    out += ["", "## Models"]
    for name, model in sorted(schema["components"]["schemas"].items()):
        out += ["", f"### {name}", ""]
        if "enum" in model:
            out.append(_type(model))
            continue
        out += ["| Field | Type | Notes |", "|---|---|---|"]
        required = model.get("required", [])
        for field, spec in model.get("properties", {}).items():
            notes = [] if field in required else ["Optional."]
            notes.append(_cell(spec.get("description", "")))
            out.append(f"| `{field}` | {_type(spec)} | {' '.join(filter(None, notes))} |")
    return "\n".join(out) + "\n"
