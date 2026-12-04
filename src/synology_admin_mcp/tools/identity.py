"""Usuarios, grupos, carpetas compartidas y permisos.

Particularidades de DSM 7 verificadas contra DSM 7.1.1:
- `SYNO.Core.User.get` devuelve `{"users": [...]}`, no un objeto.
- `additional=["groups"]` no está soportado: la pertenencia se obtiene con
  `SYNO.Core.Group.Member.list(group=...)`.
- `SYNO.Core.Share.Permission` devuelve ACEs, no permisos efectivos.
"""

from __future__ import annotations

import json
from typing import Any

from ..client import SynoClient, SynoError

DEFAULT_USER_FIELDS = ["description", "email", "expired"]
MAX_GROUPS = 100

PERMISSION_FLAGS = {
    "is_admin": "admin",
    "is_readonly": "read-only",
    "is_writable": "read-write",
    "is_deny": "deny",
}


def _call_with_fields(client: SynoClient, api: str, method: str,
                      additional: list[str], **params: Any) -> Any:
    """Reintenta sin `additional` si el DSM rechaza algún campo."""
    try:
        return client.call(api, method, additional=json.dumps(additional), **params)
    except SynoError as exc:
        if exc.code in (101, 102, 103, 104):
            return client.call(api, method, additional=json.dumps([]), **params)
        raise


def group_members(client: SynoClient) -> dict[str, list[str]]:
    """Mapa grupo → miembros, tolerante a DSM que no expone Group.Member."""
    groups = client.call("SYNO.Core.Group", "list", type="local", offset=0, limit=MAX_GROUPS) or {}
    membership: dict[str, list[str]] = {}
    for group in groups.get("groups") or []:
        name = group.get("name")
        if not name:
            continue
        try:
            data = client.call("SYNO.Core.Group.Member", "list", group=name) or {}
        except SynoError as exc:
            if exc.code in (101, 102, 103, 104, 3201):
                membership[name] = []
                continue
            raise
        membership[name] = [u.get("name") for u in data.get("users") or [] if u.get("name")]
    return membership


def list_users(client: SynoClient) -> dict[str, Any]:
    data = _call_with_fields(
        client, "SYNO.Core.User", "list", DEFAULT_USER_FIELDS,
        type="local", offset=0, limit=1000, sort_by="name", sort_direction="ASC",
    ) or {}
    membership = group_members(client)
    users = []
    for user in data.get("users") or []:
        name = user.get("name")
        users.append({
            "name": name,
            "description": user.get("description"),
            "email": user.get("email"),
            "disabled": user.get("expired") == "now",
            "groups": sorted(g for g, members in membership.items() if name in members),
        })
    return {"count": len(users), "users": users}


def list_groups(client: SynoClient) -> dict[str, Any]:
    membership = group_members(client)
    groups = []
    for name, members in membership.items():
        groups.append({"name": name, "members": len(members), "users": members})
    return {"count": len(groups), "groups": groups}


def list_shares(client: SynoClient) -> dict[str, Any]:
    data = client.call(
        "SYNO.Core.Share", "list", shareType="all",
        additional=json.dumps([
            "hidden", "encryption", "is_aclmode", "unite_permission",
            "share_quota", "recyclebin", "is_offline_share", "is_missing_share",
        ]),
    ) or {}
    shares = []
    for share in data.get("shares") or []:
        shares.append({
            "name": share.get("name"),
            "volume": share.get("vol_path"),
            "description": share.get("desc"),
            "hidden": share.get("hidden"),
            "encrypted": bool(share.get("encryption")),
            "acl_mode": share.get("is_aclmode"),
            "recycle_bin": share.get("recyclebin"),
            "quota": share.get("share_quota"),
        })
    return {"count": len(shares), "shares": shares}


def _permissions(client: SynoClient, share: str, user_group_type: str,
                 limit: int = 500) -> list[dict[str, Any]]:
    """Lista ACEs de un share. DSM no tiene un "list all" claro: probamos sin
    `action` y, si falla, con `action=find` y substr vacío."""
    base = {
        "name": share, "offset": 0, "limit": limit,
        "is_unite_permission": False, "with_inherit": True,
        "user_group_type": user_group_type,
    }
    attempts = [
        dict(base),
        dict(base, action="find", substr=""),
    ]
    for params in attempts:
        try:
            data = client.call("SYNO.Core.Share.Permission", "list", **params) or {}
        except SynoError as exc:
            if exc.code in (101, 400, 4800):
                continue
            raise
        items = data.get("items") or []
        if items:
            return items
    return []


def _norm_ace(ace: dict[str, Any], kind: str) -> dict[str, Any]:
    access = "custom"
    for flag, label in PERMISSION_FLAGS.items():
        if ace.get(flag):
            access = label
            break
    return {
        "name": ace.get("name"),
        "kind": kind,
        "access": access,
        "inherited": ace.get("inherit") not in (None, "-", ""),
        "custom": ace.get("is_custom"),
    }


def share_permissions(client: SynoClient, share: str,
                      include_groups: bool = True) -> dict[str, Any]:
    acl = _permissions(client, share, "local_user")
    entries = [_norm_ace(ace, "user") for ace in acl]
    if include_groups:
        entries += [_norm_ace(ace, "group") for ace in _permissions(client, share, "local_group")]
    return {
        "share": share,
        "count": len(entries),
        "entries": sorted(entries, key=lambda e: (e["kind"], str(e["name"]))),
        "note": "access es el ACE de DSM; el permiso efectivo combina usuario, "
                "grupos y herencia de carpeta.",
    }


def user_access(client: SynoClient, username: str,
                max_shares: int = 100) -> dict[str, Any]:
    """Permisos del usuario en cada share, uniendo sus grupos locales."""
    user_data = client.call("SYNO.Core.User", "get", name=username) or {}
    users = user_data.get("users") or []
    if not users:
        return {"user": username, "groups": [], "shares": [], "count": 0,
                "error": f"usuario no encontrado: {username}"}
    groups = sorted(g for g, members in group_members(client).items() if username in members)

    shares = (client.call("SYNO.Core.Share", "list", shareType="all") or {}).get("shares") or []
    rows = []
    for share in shares[:max_shares]:
        name = share.get("name")
        try:
            user_aces = _permissions(client, name, "local_user")
        except SynoError:
            continue
        mine = [ace for ace in user_aces if ace.get("name") == username]
        group_aces = []
        if groups:
            try:
                all_group_aces = _permissions(client, name, "local_group")
            except SynoError:
                all_group_aces = []
            group_aces = [ace for ace in all_group_aces if ace.get("name") in groups]

        chosen = None
        for ace in mine:
            if ace.get("is_deny"):
                chosen = _norm_ace(ace, "user")
                break
        if chosen is None and mine:
            chosen = _norm_ace(mine[0], "user")
        if chosen is None:
            for ace in group_aces:
                if ace.get("is_deny"):
                    chosen = _norm_ace(ace, "group")
                    break
        if chosen is None and group_aces:
            chosen = _norm_ace(group_aces[0], "group")

        if chosen and chosen["access"] != "no-access":
            rows.append({"share": name, **chosen})

    return {
        "user": username,
        "groups": groups,
        "shares": rows,
        "count": len(rows),
        "note": "Aproximación: DSM aplica además herencia ACL dentro de cada carpeta.",
    }
