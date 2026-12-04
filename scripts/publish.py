#!/usr/bin/env python3
"""Publica este directorio como repositorio en GitHub usando la REST API.

No necesita `git` instalado. Crea el repositorio si no existe y sube todo el
árbol como **un único commit** (API de Git Data), de modo que el CI se ejecute
una sola vez.

Uso:
    GITHUB_TOKEN=ghp_xxx python scripts/publish.py --repo synology-admin-mcp
    GITHUB_TOKEN=ghp_xxx python scripts/publish.py --repo synology-admin-mcp --private
    python scripts/publish.py --repo synology-admin-mcp --dry-run

Token: fine-grained PAT con "Contents: Read and write" y, para crear el repo,
"Administration: Read and write" (o un classic token con scope `repo`).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache",
             "dist", "build", ".idea", ".vscode"}
SKIP_FILES = {".env"}
SKIP_SUFFIXES = (".pyc", ".pyo")


def request(method: str, url: str, token: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "synology-admin-mcp-publisher",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read()
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"message": body[:300].decode("utf-8", "replace")}
        return exc.code, parsed


def iter_files(root: Path):
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if not path.is_file():
            continue
        if path.name in SKIP_FILES:
            continue
        if path.name.startswith(".env.") and path.name != ".env.example":
            continue
        if path.name.endswith(SKIP_SUFFIXES):
            continue
        if path.name.startswith("probe-") and path.suffix == ".json":
            continue
        yield rel, path


def ensure_repo(token: str, owner: str, name: str, org: str | None,
                description: str, private: bool) -> dict | None:
    status, repo = request("GET", f"{API}/repos/{owner}/{name}", token)
    if status == 200:
        print(f"Repositorio existente: {repo['html_url']}")
        return repo
    if status != 404:
        print(f"Error consultando el repo: {status} {repo.get('message')}", file=sys.stderr)
        return None

    endpoint = f"{API}/orgs/{owner}/repos" if org else f"{API}/user/repos"
    status, repo = request("POST", endpoint, token, {
        "name": name,
        "description": description,
        "private": private,
        "has_issues": True,
        "has_wiki": False,
        "auto_init": True,
    })
    if status not in (200, 201):
        print(f"No se pudo crear el repo: {status} {repo.get('message')}", file=sys.stderr)
        return None
    print(f"Repositorio creado: {repo['html_url']}")
    return repo


def publish_tree(token: str, owner: str, repo: str, branch: str,
                 files: list[tuple[Path, Path]], message: str) -> bool:
    """Sube todos los archivos como un único commit."""
    entries = []
    for rel, path in files:
        status, blob = request("POST", f"{API}/repos/{owner}/{repo}/git/blobs", token, {
            "content": base64.b64encode(path.read_bytes()).decode(),
            "encoding": "base64",
        })
        if status not in (200, 201):
            print(f"  FAIL {rel}: {status} {blob.get('message')}", file=sys.stderr)
            return False
        entries.append({
            "path": rel.as_posix(),
            "mode": "100755" if os.access(path, os.X_OK) else "100644",
            "type": "blob",
            "sha": blob["sha"],
        })

    status, tree = request("POST", f"{API}/repos/{owner}/{repo}/git/trees", token,
                           {"tree": entries})
    if status not in (200, 201):
        print(f"No se pudo crear el árbol: {status} {tree.get('message')}", file=sys.stderr)
        return False

    status, ref = request("GET", f"{API}/repos/{owner}/{repo}/git/ref/heads/{branch}", token)
    parents = [ref["object"]["sha"]] if status == 200 else []

    status, commit = request("POST", f"{API}/repos/{owner}/{repo}/git/commits", token, {
        "message": message,
        "tree": tree["sha"],
        "parents": parents,
    })
    if status not in (200, 201):
        print(f"No se pudo crear el commit: {status} {commit.get('message')}", file=sys.stderr)
        return False

    if parents:
        status, updated = request("PATCH", f"{API}/repos/{owner}/{repo}/git/refs/heads/{branch}",
                                  token, {"sha": commit["sha"]})
        if status not in (200, 201):
            # El commit puede no ser descendiente directo: forzamos la rama.
            status, updated = request("PATCH", f"{API}/repos/{owner}/{repo}/git/refs/heads/{branch}",
                                      token, {"sha": commit["sha"], "force": True})
    else:
        status, updated = request("POST", f"{API}/repos/{owner}/{repo}/git/refs", token,
                                  {"ref": f"refs/heads/{branch}", "sha": commit["sha"]})
    if status not in (200, 201):
        print(f"No se pudo actualizar la rama: {status} {updated.get('message')}", file=sys.stderr)
        return False

    print(f"Commit {commit['sha'][:10]} con {len(entries)} archivos en {branch}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Publica el proyecto en GitHub en un solo commit.")
    parser.add_argument("--repo", default="synology-admin-mcp")
    parser.add_argument("--org", help="Publicar en una organización en vez del usuario")
    parser.add_argument("--private", action="store_true")
    parser.add_argument("--description",
                        default="Servidor MCP de solo lectura para Synology DSM: usuarios, "
                                "carpetas, permisos, almacenamiento, backups y logs")
    parser.add_argument("--branch", default="main")
    parser.add_argument("--message", default="feat: Synology Admin MCP v0.1.0")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--root", default=".")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    files = list(iter_files(root))

    if args.dry_run:
        print(f"{len(files)} archivos a publicar:")
        for rel, _ in files:
            print(f"  {rel}")
        return 0

    token = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
    if not token:
        print("Falta GITHUB_TOKEN (fine-grained: Contents + Administration write).", file=sys.stderr)
        return 2

    status, me = request("GET", f"{API}/user", token)
    if status != 200:
        print(f"Token inválido o sin permisos: {status} {me.get('message')}", file=sys.stderr)
        return 1
    owner = args.org or me["login"]
    print(f"Autenticado como {me['login']} → destino {owner}/{args.repo}")

    repo = ensure_repo(token, owner, args.repo, args.org, args.description, args.private)
    if not repo:
        return 1
    branch = repo.get("default_branch") or args.branch

    print(f"{len(files)} archivos → un commit en {branch}")
    ok = publish_tree(token, owner, args.repo, branch, files, args.message)
    print(f"\nhttps://github.com/{owner}/{args.repo}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
