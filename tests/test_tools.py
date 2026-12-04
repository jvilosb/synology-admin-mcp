from __future__ import annotations

from synology_admin_mcp.tools import backups, identity, logs, storage, system

LOAD_INFO = {
    "disks": [
        {"id": "sata1", "device": "sda", "model": "WD40EFRX", "type": "SATA",
         "status": "normal", "smart_status": "normal", "temp": 34,
         "size_total": "4000787030016", "used_by": "pool_1", "slot_id": 1},
        {"id": "sata2", "device": "sdb", "model": "WD40EFRX", "type": "SATA",
         "status": "critical", "smart_status": "warning", "temp": 51,
         "size_total": "4000787030016", "used_by": "pool_1", "slot_id": 2},
    ],
    "pools": [
        {"id": "pool_1", "raidType": "raid_f1", "status": "degraded",
         "disks": ["sata1", "sata2"], "size": {"total": 8000000000000}},
    ],
    "volumes": [
        {"id": "volume_1", "display_name": "Volume 1", "fs_type": "btrfs",
         "status": "normal", "pool_path": "pool_1",
         "size": {"total": "8000000000000", "used": "2000000000000"}},
    ],
}


class FakeClient:
    """Sustituto mínimo: solo `try_call`/`has_api`, usado por los normalizadores."""

    def __init__(self, responses: dict, apis: set[str] | None = None):
        self.responses = responses
        self.apis = apis or set(responses)

    def has_api(self, api: str) -> bool:
        return api in self.apis

    def try_call(self, api: str, method: str, **params):
        return self.responses.get(f"{api}.{method}")

    def call(self, api: str, method: str, **params):
        return self.responses.get(f"{api}.{method}") or {}

    def api_info(self, refresh: bool = False):
        return {name: {"maxVersion": 1} for name in self.apis}

    def find_apis(self, *needles):
        return [a for a in self.apis if any(n.lower() in a.lower() for n in needles)]


def test_storage_status_normalizes_and_flags_health():
    fake = FakeClient({"SYNO.Storage.CGI.Storage.load_info": LOAD_INFO})
    result = storage.storage_status(fake)  # type: ignore[arg-type]

    assert result["health"]["ok"] is False
    assert result["health"]["unhealthy_disks"] == 1
    assert result["health"]["degraded_pools"] == 1
    assert result["disks"][0]["size"] == "3.6 TB"
    assert result["pools"][0]["raid_type"] == "SHR"
    assert result["volumes"][0]["used_pct"] == 25.0


def test_storage_status_falls_back_to_core_apis():
    fake = FakeClient({
        "SYNO.Core.Storage.Disk.list": {"disks": LOAD_INFO["disks"]},
        "SYNO.Core.Storage.Pool.list": {"pools": LOAD_INFO["pools"]},
        "SYNO.Core.Storage.Volume.list": {"volumes": LOAD_INFO["volumes"]},
    })
    result = storage.storage_status(fake)  # type: ignore[arg-type]
    assert result["source"] == "SYNO.Core.Storage.*"
    assert len(result["disks"]) == 2


ABB_TASKS = {
    "tasks": [
        {"task_id": 1, "task_name": "VM infra", "backup_type": 1, "status": "backup_done",
         "version_count": 4, "next_trigger_time": 1767225600, "share_name": "ABB",
         "target_status": "online", "devices": [{"device_id": 1}, {"device_id": 2}]},
        {"task_id": 2, "task_name": "Fileserver", "backup_type": 4, "status": "error",
         "version_count": 0, "next_trigger_time": 0, "share_name": "ABB",
         "devices": [{"device_id": 3}]},
    ]
}

ABB_LOGS = {
    "logs": [
        {"log_time": 1767000000, "log_level": 0, "task_id": 2, "task_name": "Fileserver",
         "error_code": 42, "device_name": "fs01"},
        {"log_time": 1767000100, "log_level": 2, "task_id": 1, "task_name": "VM infra"},
    ]
}


def test_backup_status_counts_and_problems():
    fake = FakeClient(
        {"SYNO.ActiveBackup.Task.list": ABB_TASKS},
        apis={"SYNO.ActiveBackup.Task"},
    )
    result = backups.backup_status(fake)  # type: ignore[arg-type]
    assert result["count"] == 2
    assert result["by_product"] == {"abb": 2}
    assert [t["id"] for t in result["problems"]] == [2]


def test_backup_logs_filters_level_and_maps_fields():
    fake = FakeClient(
        {"SYNO.ActiveBackup.Log.list_log": ABB_LOGS},
        apis={"SYNO.ActiveBackup.Log"},
    )
    result = backups.backup_logs(fake, level="error", hours=0)  # type: ignore[arg-type]
    assert result["count"] == 2
    error_logs = [log for log in result["logs"] if log["level"] == "error"]
    assert len(error_logs) == 1
    assert error_logs[0]["error_code"] == 42
    assert error_logs[0]["task"] == "Fileserver"


def test_gws_namespace_detected_by_candidate():
    fake = FakeClient({}, apis={"SYNO.ActiveBackup.Task", "SYNO.ActiveBackup.GSuite"})
    assert backups.gws_namespace(fake) == "SYNO.ActiveBackup.GSuite"  # type: ignore[arg-type]
    fake2 = FakeClient({}, apis={"SYNO.ActiveBackupGSuite"})
    assert backups.gws_namespace(fake2) == "SYNO.ActiveBackupGSuite"  # type: ignore[arg-type]


GWS_EMPTY = {
    "tasks": [],
    "service_usage": [
        {"service_type": 0, "storage_usage": 123, "mydrive_storage": 100, "teamdrive_storage": 23}
    ],
    "event_log": [],
    "users": [],
}


def test_backup_status_reports_installed_but_unconfigured():
    fake = FakeClient(
        {"SYNO.ActiveBackupGSuite.list_tasks": GWS_EMPTY},
        apis={"SYNO.ActiveBackupGSuite"},
    )
    result = backups.backup_status(fake)  # type: ignore[arg-type]
    assert result["packages"]["gws"] == "SYNO.ActiveBackupGSuite"
    assert result["configured"]["gws"] == 0
    assert result["service_usage"]["gws"][0]["mydrive"] == "100 B"
    assert "Google Workspace" in result["notes"][0]


def test_user_access_merges_groups():
    perms_user = {"items": [{"name": "ana", "is_writable": True, "inherit": "-"}]}
    perms_group = {"items": [{"name": "contabilidad", "is_readonly": True, "inherit": "-"}]}

    class AccessClient(FakeClient):
        def call(self, api, method, **params):
            if api == "SYNO.Core.User" and method == "get":
                return {"users": [{"name": "ana", "uid": 1026}]}
            if api == "SYNO.Core.Group":
                return {"groups": [{"name": "contabilidad"}, {"name": "users"}]}
            if api == "SYNO.Core.Group.Member":
                members = {"contabilidad": ["ana"], "users": ["ana", "bob"]}
                return {"users": [{"name": n} for n in members[params["group"]]]}
            if api == "SYNO.Core.Share":
                return {"shares": [{"name": "facturas"}]}
            if api == "SYNO.Core.Share.Permission":
                return perms_group if params.get("user_group_type") == "local_group" else perms_user
            return {}

    fake = AccessClient({})
    result = identity.user_access(fake, "ana")  # type: ignore[arg-type]
    assert result["groups"] == ["contabilidad", "users"]
    assert result["shares"][0]["access"] == "read-write"
    assert result["count"] == 1


def test_list_users_includes_group_membership():
    class UsersClient(FakeClient):
        def call(self, api, method, **params):
            if api == "SYNO.Core.User":
                return {"users": [{"name": "ana", "description": ""}]}
            if api == "SYNO.Core.Group":
                return {"groups": [{"name": "contabilidad"}]}
            if api == "SYNO.Core.Group.Member":
                return {"users": [{"name": "ana"}]}
            return {}

    result = identity.list_users(UsersClient({}))  # type: ignore[arg-type]
    assert result["users"][0]["groups"] == ["contabilidad"]



def test_dsm_logs_returns_note_when_nothing_available():
    fake = FakeClient({}, apis=set())
    result = logs.dsm_logs(fake)  # type: ignore[arg-type]
    assert result["count"] == 0
    assert "probe" in result["note"]


def test_system_overview_converts_units():
    fake = FakeClient({
        "SYNO.Core.System.info": {
            "model": "DS923+", "firmware_ver": "DSM 7.2.1", "up_time": "100:30:00",
            "sys_temp": 38, "cpu_cores": "4", "cpu_series": "AMD Ryzen R1600",
        },
        "SYNO.Core.System.Utilization.get": {
            "cpu": {"user_load": 6, "system_load": 3, "1min_load": 45,
                    "5min_load": 60, "15min_load": 75},
            "memory": {"memory_size": 8388608, "avail_real": 3145728,
                       "total_swap": 2097152, "swap_usage": 0},
            "network": [{"device": "total", "rx": 1234, "tx": 4321}],
        },
        "SYNO.Storage.CGI.Storage.load_info": {
            "volumes": [{"size": {"total": "1000000000", "used": "250000000"}}],
        },
    })
    result = system.system_overview(fake)  # type: ignore[arg-type]
    assert result["uptime"] == "4d 4h 30m"
    assert result["memory"]["total"] == "8.0 GB"
    assert result["memory"]["used_pct"] == 62.5
    assert result["cpu"]["load_1m"] == 0.45
    assert result["storage"]["used_pct"] == 25.0

