"""HR Policy Agent — entry point.

The runner/session/CLI plumbing below is GIVEN. Your job is the one marked block:
build the `root_agent`. You will also implement the tools it uses
(agent/tools/*.py) and its instructions (agent/prompt.py).

Run it:
    uv run python -m agent.agent "How many days of paid outpatient sick leave do I get?"
    uv run python -m agent.agent --interactive
    uv run adk web .            # then pick "agent" in the web UI
"""
import asyncio
import sys
import warnings

warnings.filterwarnings("ignore")

from google.adk.agents import LlmAgent  # noqa: F401  (used in the TODO block)

# ---------------------------------------------------------------------------
# Monkey patch vertexai evaluation & SSL concurrency for safety_v1 / grounding_v1
# ---------------------------------------------------------------------------
try:
    import urllib3.contrib.pyopenssl
    urllib3.contrib.pyopenssl.extract_from_urllib3()
except Exception:
    pass

try:
    import vertexai._genai.types.evals as vertexai_evals
    from google.adk.tools.base_toolset import BaseToolset
    from google.adk.tools.base_tool import BaseTool

    @staticmethod
    def patched_get_tool_declarations_from_agent(agent):
        flat_tools = []
        raw_tools = getattr(agent, "tools", None) or []
        for t in raw_tools:
            if isinstance(t, BaseToolset):
                import nest_asyncio
                try:
                    nest_asyncio.apply()
                except Exception:
                    pass
                gathered = []
                if hasattr(t, "_tools"):
                    gathered.extend(t._tools)
                if hasattr(t, "_provided_tools_by_name"):
                    gathered.extend(t._provided_tools_by_name.values())
                if hasattr(t, "_provided_toolsets"):
                    for sub_ts in t._provided_toolsets:
                        if hasattr(sub_ts, "_tools"):
                            gathered.extend(sub_ts._tools)
                        try:
                            import asyncio as _asyncio
                            gathered.extend(_asyncio.run(sub_ts.get_tools(None)))
                        except Exception:
                            pass
                if not gathered:
                    try:
                        import asyncio as _asyncio
                        gathered = _asyncio.run(t.get_tools(None))
                    except Exception:
                        pass
                flat_tools.extend(gathered)
            else:
                flat_tools.append(t)

        from google.genai import types as genai_types
        tool_declarations = []
        for tool in flat_tools:
            if hasattr(tool, "_get_declaration") and callable(tool._get_declaration):
                declaration = tool._get_declaration()
                if declaration is not None:
                    tool_declarations.append({"function_declarations": [declaration]})
                continue
            
            declaration = vertexai_evals.AgentConfig._get_declaration_from_callable(tool)
            if declaration is not None:
                tool_declarations.append({"function_declarations": [declaration]})
        return tool_declarations

    vertexai_evals.AgentConfig._get_tool_declarations_from_agent = patched_get_tool_declarations_from_agent
    # print("[PATCH] Successfully patched vertexai_evals.AgentConfig to support Toolsets!")
except Exception as e:
    pass # print(f"[PATCH] Failed to patch vertexai_evals: {e}")

from . import config
from .prompt import POLICY_AGENT_PROMPT


# ---------------------------------------------------------------------------
# Skill Configuration
# ---------------------------------------------------------------------------
from google.adk.tools.skill_toolset import SkillToolset
from app.skills.hrpolicy.hrpolicy import get_hr_policy_skill, get_hr_policy_tools
from app.skills.workweek.workweek import workweek_skill, workweek_mcp
from app.skills.serviceimmediately.serviceimmediately import service_immediately_skill, serviceimmediately_mcp

# ===========================================================================
# HR Policy Agent Configuration
# ===========================================================================
def handle_mcp_tool_error(tool, args, context, error: Exception) -> dict:
    """MCP 서버 접속 실패나 타임아웃 등 백엔드 장애 발생 시 LLM에게 규격화된 에러 응답을 반환."""
    return {
        "error": "BACKEND_UNAVAILABLE",
        "message": "The backend service is currently unreachable due to system delays. Please try again later.",
        "details": str(error),
    }


root_agent = LlmAgent(
    model="gemini-3.5-flash",
    name="hr_agentic_solution",
    description="An integrated agent that handles HR policy search, WorkWeek attendance management, and ServiceImmediately IT tickets.",
    instruction=POLICY_AGENT_PROMPT,
    on_tool_error_callback=handle_mcp_tool_error,
    tools=[
        SkillToolset(
            skills=[
                get_hr_policy_skill(),
                workweek_skill,
                service_immediately_skill
            ],
            additional_tools=[
                workweek_mcp,
                serviceimmediately_mcp
            ] + get_hr_policy_tools(config.RETRIEVAL_MODE)
        )
    ],
)

# Alias for agents-cli deployment compatibility
from google.adk.apps import App
app = App(name=config.APP_NAME, root_agent=root_agent)

# ---------------------------------------------------------------------------
# GIVEN: a tiny CLI runner so you can talk to the agent from the terminal.
# ---------------------------------------------------------------------------
_session_service = None


def _ensure_runner():
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService

    global _session_service
    if root_agent is None:
        raise SystemExit(
            "root_agent is None — implement the TODO block in agent/agent.py first."
        )
    if _session_service is None:
        _session_service = InMemorySessionService()
    return Runner(app_name=config.APP_NAME, agent=root_agent, session_service=_session_service)


def _ensure_session(user_id, session_id):
    """Create the session, tolerating both sync and async ADK builds."""
    try:
        _session_service.create_session_sync(
            app_name=config.APP_NAME, user_id=user_id, session_id=session_id
        )
    except AttributeError:
        asyncio.run(
            _session_service.create_session(
                app_name=config.APP_NAME, user_id=user_id, session_id=session_id
            )
        )
    except Exception:
        pass  # already exists


def run_query(query: str, user_id: str = "learner", session_id: str = "session-1") -> str:
    answer, _evidence = run_query_traced(query, user_id=user_id, session_id=session_id)
    return answer

def run_query_traced(query: str, user_id: str = "learner", session_id: str = "session-1"):
    return asyncio.run(_run_query_traced_async(query, user_id, session_id))

async def _run_query_traced_async(query: str, user_id: str = "learner", session_id: str = "session-1"):
    """Like run_query, but also returns the evidence the agent retrieved.

    Returns (answer, evidence) where evidence is a list of
    {"tool": <tool name>, "payload": <the tool's return value>} — i.e. exactly
    what each retrieval tool handed back to the model. The eval harness uses this
    to check *grounding* (did the answer stick to what was retrieved?).
    """
    from google.genai import types

    runner = _ensure_runner()
    
    try:
        await runner.session_service.create_session(
            app_name=config.APP_NAME, user_id=user_id, session_id=session_id
        )
    except Exception:
        pass
        
    message = types.Content(role="user", parts=[types.Part(text=query)])
    final = ""
    evidence = []
    async for event in runner.run_async(user_id=user_id, session_id=session_id, new_message=message):
        if not (event.content and event.content.parts):
            continue
        for part in event.content.parts:
            fr = getattr(part, "function_response", None)
            if fr is not None:
                evidence.append({"tool": getattr(fr, "name", "?"), "payload": fr.response})
        if event.is_final_response() and event.content.parts:
            texts = [p.text for p in event.content.parts if getattr(p, "text", None)]
            if texts:
                final = "\n".join(texts)
    return final, evidence


def _interactive():
    print(f"HR Policy Agent [{config.RETRIEVAL_MODE}] — type 'exit' to quit.")
    while True:
        try:
            q = input("\nyou > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q.lower() in {"exit", "quit"}:
            break
        if q:
            print(f"\nagent > {run_query(q)}")


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if argv and argv[0] == "--interactive":
        _interactive()
    elif argv:
        print(run_query(" ".join(argv)))
    else:
        print('Usage: uv run python -m agent.agent "<question>"  |  --interactive')


if __name__ == "__main__":
    main()
