from pathlib import Path
from google.adk.skills import load_skill_from_dir

def get_hr_policy_skill():
    return load_skill_from_dir(Path(__file__).parent)

def get_hr_policy_tools(mode: str):
    tools = []
    if mode in ("okf", "hybrid"):
        from app.tools.okf_tool import list_concepts, read_concept
        tools += [list_concepts, read_concept]
    if mode in ("rag", "hybrid"):
        from app.tools.rag_tool import search_policy_docs
        tools += [search_policy_docs]
    return tools
