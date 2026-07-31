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
from datetime import date
import re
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
    urllib3.contrib.pyopenssl.inject_into_urllib3 = lambda: None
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
def handle_mcp_tool_error(tool, args, error: Exception, tool_context=None, **kwargs) -> dict:
    """MCP 서버 접속 실패나 타임아웃 등 백엔드 장애 발생 시 LLM에게 규격화된 에러 응답을 반환."""
    return {
        "error": "BACKEND_UNAVAILABLE",
        "message": "The backend service is currently unreachable due to system delays. Please try again later.",
        "details": str(error),
    }


# WorkWeek (HCM) All Tools & CUD Tools
WORKWEEK_TOOLS = {
    "get_employee_balances",
    "request_time_off",
    "update_personal_info",
    "get_personal_info",
    "cancel_leave_request",
    "get_current_employee_id",
}

WORKWEEK_CUD_TOOLS = {
    "request_time_off",
    "update_personal_info",
    "cancel_leave_request",
}


def _has_consulted_hrpolicy(context) -> bool:
    """세션 대화 이벤트 중 hrpolicy 툴(read_concept, list_concepts)이 호출된 이력이 있는지 확인."""
    if not context or not getattr(context, "session", None):
        return True
    for event in getattr(context.session, "events", []):
        content = getattr(event, "content", None)
        if content and getattr(content, "parts", None):
            for part in content.parts:
                fc = getattr(part, "function_call", None)
                fr = getattr(part, "function_response", None)
                name = getattr(fc, "name", None) or getattr(fr, "name", None)
                if name in {"list_concepts", "read_concept"}:
                    return True
    return False


def _get_remaining_balance(context, leave_type: str) -> float | None:
    """세션 대화 이벤트 중 get_employee_balances 결과가 있으면 해당 leave_type의 잔여 일수를 파싱."""
    if not context or not getattr(context, "session", None):
        return None
    leave_type_lower = (leave_type or "").lower()
    for event in reversed(getattr(context.session, "events", [])):
        content = getattr(event, "content", None)
        if content and getattr(content, "parts", None):
            for part in content.parts:
                fr = getattr(part, "function_response", None)
                if fr and getattr(fr, "name", "") == "get_employee_balances":
                    res_text = ""
                    resp = getattr(fr, "response", None)
                    if isinstance(resp, dict):
                        res_text = str(resp.get("result", ""))
                    elif resp:
                        res_text = str(resp)
                    for line in res_text.splitlines():
                        if leave_type_lower in line.lower() and "remaining" in line.lower():
                            m = re.search(r"(\d+(?:\.\d+)?)\s*days\s*remaining", line, re.IGNORECASE)
                            if m:
                                return float(m.group(1))
    return None


def workweek_guardrail_before_tool(tool, args, tool_context=None, **kwargs) -> dict | None:
    """workweek_skill 툴이 호출될 때만 실행되는 WorkWeek 가드레일 콜백."""
    context = tool_context or kwargs.get("context")
    tool_name = getattr(tool, "name", getattr(tool, "__name__", str(tool)))

    # 1. workweek_skill 툴이 호출될 때만 실행 (그 외 툴은 무시)
    if tool_name not in WORKWEEK_TOOLS:
        return None

    args = args or {}

    # 2. WorkWeek CUD(Write) 툴 호출 시 선행 조건(hrpolicy 조회) 검증
    if tool_name in WORKWEEK_CUD_TOOLS:
        if not _has_consulted_hrpolicy(context):
            return {
                "error": "GUARDRAIL_BLOCKED",
                "message": "Precondition failed: You MUST consult 'hrpolicy' first before executing any WorkWeek CUD tool.",
            }

    # 3. Balance Constraints & Temporal Validity (request_time_off 툴 가드레일)
    if tool_name == "request_time_off":
        days = args.get("days")
        if days is not None:
            try:
                days_val = float(days)
                if days_val <= 0:
                    return {
                        "error": "BALANCE_CONSTRAINT_VIOLATION",
                        "message": "Requested leave days must be a positive number greater than 0.",
                    }
                leave_type = str(args.get("leave_type", "Vacation"))
                remaining = _get_remaining_balance(context, leave_type)
                if remaining is not None and days_val > remaining:
                    return {
                        "error": "BALANCE_CONSTRAINT_VIOLATION",
                        "message": f"Leave request for {days_val} days exceeds your accrued {leave_type} balance ({remaining} days remaining).",
                    }
                elif remaining is None:
                    max_limit = 20.0 if "vacation" in leave_type.lower() else (10.0 if "sick" in leave_type.lower() else 30.0)
                    if days_val > max_limit:
                        return {
                            "error": "BALANCE_CONSTRAINT_VIOLATION",
                            "message": f"Leave request for {days_val} days exceeds maximum possible {leave_type} balance ({max_limit} days).",
                        }
            except (ValueError, TypeError):
                return {
                    "error": "BALANCE_CONSTRAINT_VIOLATION",
                    "message": "Requested leave days must be a valid numeric value.",
                }

        start_date_str = str(args.get("start_date", "")).strip()
        end_date_str = str(args.get("end_date", "")).strip()
        if start_date_str and end_date_str:
            try:
                s_date = date.fromisoformat(start_date_str)
                e_date = date.fromisoformat(end_date_str)
                if s_date > e_date:
                    return {
                        "error": "TEMPORAL_VALIDITY_ERROR",
                        "message": f"Start date ({start_date_str}) cannot be later than end date ({end_date_str}).",
                    }
                if s_date < date.today():
                    return {
                        "error": "TEMPORAL_VALIDITY_ERROR",
                        "message": f"Cannot request leave for past dates (start date {start_date_str} is before today {date.today().isoformat()}).",
                    }
            except ValueError:
                return {
                    "error": "TEMPORAL_VALIDITY_ERROR",
                    "message": f"Invalid date format for start_date ('{start_date_str}') or end_date ('{end_date_str}'). Dates must be in YYYY-MM-DD format.",
                }

    # 4. Format Restrictions (update_personal_info 툴 가드레일)
    if tool_name == "update_personal_info":
        phone = str(args.get("phone", "")).strip()
        if phone:
            digits = re.sub(r"\D", "", phone)
            if len(digits) < 7 or len(digits) > 15 or not re.match(r"^[\d\+\-\(\)\s]+$", phone):
                return {
                    "error": "FORMAT_RESTRICTION_VIOLATION",
                    "message": f"Invalid phone number format: '{phone}'. Must be a valid telephone number (7-15 digits, allowing +, -, spaces, or parentheses).",
                }
        email = str(args.get("email", "")).strip()
        if email:
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                return {
                    "error": "FORMAT_RESTRICTION_VIOLATION",
                    "message": f"Invalid email format: '{email}'.",
                }

    # 5. 사전 조건을 만족하거나 Read-only 툴인 경우 정상 실행 허용
    return None


root_agent = LlmAgent(
    model="gemini-3.5-flash",
    name="hr_agentic_solution",
    description="An integrated agent that handles HR policy search, WorkWeek attendance management, and ServiceImmediately IT tickets.",
    instruction=POLICY_AGENT_PROMPT,
    before_tool_callback=workweek_guardrail_before_tool,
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
