from __future__ import annotations

import asyncio

from synology_admin_mcp.server import mcp


def test_expected_tools_are_registered():
    tools = asyncio.run(mcp.get_tools())
    names = set(tools)
    expected = {
        "nas_overview", "system_utilization", "installed_packages",
        "storage_status", "storage_disks", "volume_usage",
        "list_users", "list_groups", "list_shares", "share_permissions", "user_access",
        "backup_status", "backup_versions", "backup_logs",
        "scheduled_tasks", "task_history", "failing_tasks",
        "dsm_logs", "recent_errors",
        "api_catalog", "raw_api_call",
    }
    assert expected <= names


def test_every_tool_has_a_description():
    tools = asyncio.run(mcp.get_tools())
    missing = [name for name, tool in tools.items() if not (tool.description or "").strip()]
    assert missing == []
