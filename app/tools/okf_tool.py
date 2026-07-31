"""Track B — OKF retrieval tools.

The agent uses these to *navigate* the Open Knowledge Format bundle in knowledge/:
first list what concepts exist, then read the most relevant one. No vector DB.

You implement two functions. Keep the return shapes exactly as documented — the
prompt and the agent rely on them.
"""
import os
import re
import yaml
from .. import config

FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)

def list_concepts() -> dict:
    """List the policy concepts available in the OKF bundle.

    Returns:
        {"concepts": [{"id": str, "title": str, "description": str}, ...]}
        where `id` is the concept path without the .md suffix,
        e.g. "leave/bereavement-leave".
    """
    concepts = []
    if not os.path.isdir(config.KNOWLEDGE_DIR):
        return {"concepts": []}

    for dirpath, _, files in os.walk(config.KNOWLEDGE_DIR):
        for name in files:
            if not name.endswith(".md") or name in {"index.md", "log.md"}:
                continue
            path = os.path.join(dirpath, name)
            with open(path, "r", encoding="utf-8") as fh:
                text = fh.read()
            m = FRONTMATTER_RE.match(text)
            if m:
                try:
                    fm = yaml.safe_load(m.group(1)) or {}
                    rel_path = os.path.relpath(path, config.KNOWLEDGE_DIR)
                    concept_id = rel_path[:-3]  # Strip .md
                    concepts.append({
                        "id": concept_id,
                        "title": fm.get("title", ""),
                        "description": fm.get("description", "")
                    })
                except yaml.YAMLError:
                    pass
    return {"concepts": concepts}


def read_concept(concept_id: str) -> dict:
    """Read one OKF concept's content and citation.

    Args:
        concept_id: e.g. "03-other-compassionate-unpaid-leaves/3.1-bereavement-leave-global" (no .md).

    Returns:
        {"content": str, "title": str, "resource": str | None}
        where `content` is the markdown body (after the frontmatter) and
        `resource` is the frontmatter `source` (or `resource`) reference if present.
    """
    # Guard against path traversal
    if ".." in concept_id or concept_id.startswith("/"):
        return {"content": "Invalid concept_id", "title": "", "resource": None}

    path = os.path.join(config.KNOWLEDGE_DIR, concept_id + ".md")
    if not os.path.exists(path):
        return {"content": f"Concept {concept_id} not found.", "title": "", "resource": None}

    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()

    m = FRONTMATTER_RE.match(text)
    if not m:
        return {"content": text, "title": "", "resource": None}

    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        fm = {}

    content = text[m.end():]
    title = fm.get("title", "")
    resource = fm.get("source") or fm.get("resource")

    return {
        "content": content.strip(),
        "title": title,
        "resource": resource
    }
