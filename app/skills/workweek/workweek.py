import os
from pathlib import Path
from google.adk.skills import load_skill_from_dir
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset, StreamableHTTPConnectionParams

workweek_mcp = McpToolset(
    connection_params=StreamableHTTPConnectionParams(
        url="https://mock-saas.aishprabhat.demo.altostrat.com/work-week/mcp/",
        headers={"X-MCP-Token": os.getenv("MCP_TOKEN", "")}
    )
)

workweek_skill = load_skill_from_dir(Path(__file__).parent)
