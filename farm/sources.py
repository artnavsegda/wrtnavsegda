"""Источник пакета: ветка/репозиторий и коммит из Makefile."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .config import Farm, Flavor


def makefile_packages(path: Path) -> list[str]:
    if not path.exists():
        return []
    text = path.read_text(errors="replace")
    m = re.search(r"^PKG_NAME\s*:?=\s*(\S+)", text, re.M)
    pkg = m.group(1) if m else ""
    names = []
    for m in re.finditer(r"BuildPackage,\s*(\$\(PKG_NAME\)[^,)\s]*|[\w.-]+)", text):
        name = m.group(1).replace("$(PKG_NAME)", pkg)
        if name:
            names.append(name)
    return names


def _pin(text: str, prefix: str) -> tuple[str, str]:
    b = re.search(rf"^{prefix}_BRANCH\??\s*:?=\s*(\S+)", text, re.M)
    h = re.search(rf"^{prefix}_PINNED\??\s*:?=\s*([0-9a-f]{{7,40}})", text, re.M)
    return (b.group(1) if b else ""), (h.group(1) if h else "")


def _url(text: str) -> str:
    m = re.search(r"^PKG_SOURCE_URL\s*:?=\s*(\S+)", text, re.M)
    return m.group(1) if m else ""


def repo_dirs(farm: Farm) -> list[str]:
    """Все каталоги репозитория с Makefile, объявляющим пакеты."""
    out = []
    for p in sorted(farm.repo.iterdir()):
        if not p.is_dir() or p.name.startswith("."):
            continue
        mk = p / "Makefile"
        if mk.exists() and makefile_packages(mk):
            out.append(p.name)
    return out


def source_of(farm: Farm, d: str, halo_text: str | None = None) -> dict:
    repo_dir = farm.repo
    if halo_text is None:
        halo = repo_dir / "halo.mk"
        halo_text = halo.read_text(errors="replace") if halo.exists() else ""
    mk = repo_dir / d / "Makefile"
    text = mk.read_text(errors="replace") if mk.exists() else ""
    if "../halo.mk" in text:
        repo, commit = _pin(halo_text, "HALO")
        url = _url(halo_text)
    elif "AURORA_PINNED" in text:
        repo, commit = _pin(text, "AURORA")
        url = _url(text)
    else:
        h = re.search(r"^PKG_SOURCE_VERSION\s*:?=\s*([0-9a-f]{7,40})", text, re.M)
        url = _url(text)
        repo = url.rstrip("/").split("/")[-1].removesuffix(".git") if url else ""
        commit = h.group(1) if h else ""
    return {"repo": repo or "в репо", "commit": commit[:7], "commit_full": commit, "url": url}


def source_map(farm: Farm, flavor: Flavor | None = None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    halo = farm.repo / "halo.mk"
    halo_text = halo.read_text(errors="replace") if halo.exists() else ""
    for d in repo_dirs(farm):
        info = source_of(farm, d, halo_text)
        for n in makefile_packages(farm.repo / d / "Makefile") or [d]:
            out[n] = info
    return out


def changed_paths(repo: Path, since: str, until: str = "HEAD") -> set[str] | None:
    """Файлы, изменившиеся между сборкой и текущим HEAD.

    None — сравнить не удалось (старый коммит потерян, git недоступен):
    лучше не показывать «устарело», чем показать ложное.
    """
    if not since:
        return None
    proc = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", f"{since}..{until}"],
        capture_output=True, text=True,
    )
    if proc.returncode:
        return None
    return {line.strip() for line in proc.stdout.splitlines() if line.strip()}


def shared_includes(makefile_text: str) -> list[str]:
    """Общие файлы, которые подключает Makefile пакета (../halo.mk и т.п.)."""
    return re.findall(r"^-?include\s+\.\./([^\s#]+)", makefile_text, re.M)


def _mkv(text: str, name: str) -> str:
    """Значение переменной Makefile: NAME=, NAME:=, NAME?=."""
    m = re.search(rf"^{name}\??\s*:?=\s*(\S+)", text, re.M)
    return m.group(1) if m else ""


def ref_of(farm: Farm, d: str, halo_text: str | None = None) -> dict:
    """Ветка и запасной пин, из которых пакет берёт исходник."""
    mk = farm.repo / d / "Makefile"
    text = mk.read_text(errors="replace") if mk.exists() else ""
    if halo_text is None:
        halo = farm.repo / "halo.mk"
        halo_text = halo.read_text(errors="replace") if halo.exists() else ""
    if "../halo.mk" in text:
        return {
            "url": _url(text) or _url(halo_text),
            "branch": _mkv(text, "HALO_BRANCH") or _mkv(halo_text, "HALO_BRANCH"),
            "pin": _mkv(text, "HALO_PINNED") or _mkv(halo_text, "HALO_PINNED"),
        }
    if "AURORA_PINNED" in text:
        return {"url": _url(text), "branch": _mkv(text, "AURORA_BRANCH"), "pin": _mkv(text, "AURORA_PINNED")}
    if "HORIZON_UC_PINNED" in text:
        return {"url": _url(text), "branch": _mkv(text, "HORIZON_UC_BRANCH"), "pin": _mkv(text, "HORIZON_UC_PINNED")}
    return {"url": _url(text), "branch": "", "pin": _mkv(text, "PKG_SOURCE_VERSION")}


def remote_head(url: str, branch: str, timeout: int = 8) -> str:
    """Текущая голова ветки на сервере; "" — узнать не удалось."""
    if not url or not branch:
        return ""
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=5",
    }
    try:
        proc = subprocess.run(
            ["git", "ls-remote", "--heads", url, f"refs/heads/{branch}"],
            capture_output=True, text=True, timeout=timeout, env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if proc.returncode:
        return ""
    for line in proc.stdout.splitlines():
        head = line.split("\t", 1)[0].strip()
        if re.fullmatch(r"[0-9a-f]{40}", head):
            return head
    return ""
