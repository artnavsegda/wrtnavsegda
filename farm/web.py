"""Веб-интерфейс фермы: состояние, пакеты, апстрим, конфиги, сборка и публикация.

Без зависимостей: ThreadingHTTPServer + статика + JSON API.
Слушает 127.0.0.1 по умолчанию — наружу выставляется через nginx.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import threading
import shlex
import sys
from datetime import datetime
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import buildbot, config, opkgcfg, repos, state
from .sources import (
    changed_paths, makefile_packages, ref_of, remote_head, repo_dirs, shared_includes, source_map,
)

STATIC = Path(__file__).resolve().parent / "static"
PROJECT = Path(__file__).resolve().parent
MAX_LOG = 400


def _json_default(o):
    return str(o)


def _git(repo: Path, *args: str) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=15
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _feed_index(path: Path) -> list[dict]:
    """Пакеты опубликованного фида из Packages."""
    if not path.exists():
        return []
    out, cur = [], {}
    for line in path.read_text(errors="replace").splitlines():
        if not line.strip():
            if cur:
                out.append(cur)
                cur = {}
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        if key in ("package", "version", "architecture", "depends", "installed-size", "filename"):
            cur[key] = value.strip()
    if cur:
        out.append(cur)
    return [
        {
            "name": p.get("package", ""),
            "version": p.get("version", ""),
            "arch": p.get("architecture", ""),
            "depends": p.get("depends", ""),
            "size": int(p.get("installed-size", "0") or 0),
        }
        for p in out
    ]


class App:
    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self._heads: dict[tuple[str, str], tuple[float, str]] = {}

    def _branch_head(self, url: str, branch: str) -> str:
        """Голова ветки с кэшем: 60 с успешный ответ, 30 с — неудача."""
        key = (url, branch)
        now = time.time()
        cached = self._heads.get(key)
        if cached:
            ts, head = cached
            if now - ts < (60 if head else 30):
                return head
        head = remote_head(url, branch)
        if not head and cached:
            return cached[1]
        self._heads[key] = (now, head)
        return head

    # ---------- данные ----------

    def payload_state(self) -> dict:
        farm = config.load()
        farm.ensure_dirs()
        conn = state.connect(farm.state_dir)
        repo = farm.repo
        head = _git(repo, "rev-parse", "HEAD")
        branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        dirty = bool(_git(repo, "status", "--porcelain"))

        builds = []
        for row in state.recent_builds(conn, 12):
            item = {
                "id": row["id"],
                "flavor": row["flavor"],
                "platform": row["platform"],
                "started": row["started"],
                "finished": row["finished"],
                "status": row["status"],
                "release": row["release"],
                "published": bool(row["published"]),
                "pid": row["pid"] if "pid" in row.keys() else None,
            }
            if item["status"] == "running":
                item["live"] = _live_progress(farm, item)
            builds.append(item)

        platforms = [
            {
                "name": p.name,
                "board": p.board,
                "target": p.target,
                "arch": p.arch,
                "release": p.release,
                "status": p.status,
                "sdk": str(p.sdk or ""),
                "sdk_ok": bool(p.sdk and p.sdk.exists()),
                "feeds": str(p.feeds or ""),
                "extras": list(p.extras),
                "brands": list(p.brands),
            }
            for p in farm.platforms.values()
        ]

        flavors = []
        for f in farm.flavors.values():
            fb = state.last_build(conn, f.name)
            pub = state.last_publish(conn, f.feed)
            index = farm.publish_root / f.feed / "Packages"
            feed_info = {"exists": index.exists(), "packages": 0, "ts": None}
            if index.exists():
                feed_info["packages"] = len(_feed_index(index))
                feed_info["ts"] = datetime.fromtimestamp(index.stat().st_mtime).astimezone().isoformat(timespec="seconds")
            flavors.append(
                {
                    "name": f.name,
                    "brand": f.brand,
                    "feed": f.feed,
                    "packages": str(f.packages),
                    "sdk_platform": f.sdk_platform,
                    "last_build": _build_row(fb) if fb else None,
                    "last_publish": dict(pub) if pub else None,
                    "feed_packages": _feed_index(index),
                    "feed_info": feed_info,
                }
            )

        pull = state.last_pull(conn)
        return {
            "farm": {
                "repo": str(repo),
                "head": head,
                "branch": branch,
                "dirty": dirty,
                "channel": farm.channel,
                "buildbot": farm.buildbot,
                "farm_base": farm.farm_base,
                "publish_root": str(farm.publish_root),
            },
            "platforms": platforms,
            "flavors": flavors,
            "builds": builds,
            "pull": dict(pull) if pull else None,
            "upstream": self.payload_upstream(farm, conn, builds),
        }

    def payload_upstream(self, farm, conn, builds) -> dict:
        repo = farm.repo
        head = _git(repo, "rev-parse", "HEAD")
        base = ""
        for b in builds:
            if b.get("published"):
                row = conn.execute("select manifest from builds where id=?", (b["id"],)).fetchone()
                if row and row["manifest"]:
                    base = json.loads(row["manifest"]).get("refs", {}).get("repo_head", "")
                    break
        out = _git(repo, "log", "-200", "--date=short", "--format=%h\t%ad\t%s")
        commits = []
        for line in out.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3:
                commits.append(
                    {
                        "hash": parts[0],
                        "date": parts[1],
                        "subject": parts[2],
                        "published": bool(base) and base.startswith(parts[0]),
                        "head": parts[0] == head[:7],
                    }
                )
        return {"head": head, "base": base, "commits": commits}

    def _configs(self, farm, flavor_name: str, platform_name: str = "") -> dict:
        flavor = farm.flavors[flavor_name]
        platform = farm.platforms[platform_name or flavor.sdk_platform]
        try:
            manifest = buildbot.fetch_manifest(
                farm.buildbot, farm.state_dir / "buildbot.json", max_age=900
            )
            info = buildbot.find_latest(manifest, farm.channel, flavor.brand, platform.board)
        except buildbot.BuildbotError as e:
            return {"error": f"buildbot: {e}"}
        sdk = str(platform.sdk or "")
        return {
            "buildbot": {"path": info.path, "version": info.version, "number": info.number},
            "dist": opkgcfg.distfeeds(farm, flavor, platform, info, sdk),
            "custom": opkgcfg.customfeeds(farm, flavor, platform, info, sdk),
        }

    def payload_packages(self, flavor_name: str) -> dict:
        farm = config.load()
        conn = state.connect(farm.state_dir)
        flavor = farm.flavor(flavor_name)
        feed = _feed_index(farm.publish_root / flavor.feed / "Packages")

        last = state.last_build(conn, flavor.name)
        build_pkgs: dict[str, dict] = {}
        build = None
        if last:
            build = _build_row(last)
            row = conn.execute("select manifest from builds where id=?", (last["id"],)).fetchone()
            if row and row["manifest"]:
                manifest = json.loads(row["manifest"])
                build = {**build, "refs": manifest.get("refs", {}), "buildbot": manifest.get("buildbot", {})}
                build_pkgs = {p["name"]: p for p in manifest.get("packages", [])}

        plan = _plan(farm, flavor)
        sources = source_map(farm, flavor)
        baselines = _package_baselines(conn, flavor.name)
        try:
            head_now = _git(farm.repo, "rev-parse", "HEAD")
        except Exception:  # noqa: BLE001 — без git просто не показываем устаревшие
            head_now = ""
        changed_cache: dict[str, set[str] | None] = {}
        stale_memo: dict[str, str] = {}
        refs_cache: dict[str, dict] = {}

        def ref_for(directory: str) -> dict:
            if directory not in refs_cache:
                refs_cache[directory] = ref_of(farm, directory) if directory else {}
            return refs_cache[directory]

        def source_view(name: str, directory: str) -> dict:
            info = dict(sources.get(name) or {})
            ref = ref_for(directory) if directory else {}
            if ref.get("branch") and ref.get("url"):
                head = self._branch_head(ref["url"], ref["branch"])
                if head:
                    info.update({"repo": ref["branch"], "commit": head[:7], "commit_full": head})
            return info

        def changed_for(head: str):
            if head not in changed_cache:
                changed_cache[head] = changed_paths(farm.repo, head, head_now) if head else None
            return changed_cache[head]

        def stale_of(name: str, directory: str) -> str:
            if not directory:
                return ""
            if name in stale_memo:
                return stale_memo[name]
            base = baselines.get(name) or {}
            refs = base.get("refs") or {}
            built = next((p for p in base.get("packages", []) if p.get("name") == name), None)
            mk = farm.repo / directory / "Makefile"
            shared = tuple(shared_includes(mk.read_text(errors="replace"))) if mk.exists() else ()
            ref = ref_for(directory)
            info = sources.get(name) or {}
            current_commit = str(info.get("commit_full") or "")
            current_repo = str(info.get("repo") or "")
            if ref.get("branch") and ref.get("url"):
                head = self._branch_head(ref["url"], ref["branch"])
                # Пин не ведётся при роллинг-релизах: без ответа сервера
                # считаем, что сравнить нечем, и не показываем ложное «устарело».
                current_commit = head
                current_repo = ref["branch"] or current_repo
            elif ref.get("pin"):
                current_commit = ref["pin"]
            reason = _stale_reason(
                name, directory, built,
                {"repo": current_repo, "commit_full": current_commit},
                changed_for(str(refs.get("repo_head") or "")), shared,
            )
            stale_memo[name] = reason
            return reason
        stages = _progress(farm, dict(last), len(farm.packages(flavor))) if last else None
        phase = _build_phase(farm, dict(last)) if last and last["status"] == "running" else ""
        done_all = last is not None and last["status"] == "ok"

        failed_targets = _failed_targets(farm, dict(last), plan) if last and last["status"] in ("failed", "stopped") else set()

        def failed_of(name: str, directory: str) -> bool:
            return bool(failed_targets) and (name in failed_targets or (directory and directory in failed_targets))

        def state_of(name: str) -> str:
            if name not in plan or last is None:
                return ""
            if last["status"] in ("failed", "stopped"):
                return ""
            if done_all:
                return "built"
            if not stages:
                return ""
            d = plan[name][1]
            if d in stages["done"]:
                return "built"
            if d == stages["current"]:
                return "building"
            return "pending" if stages["full"] else ""

        rows, seen = [], set()
        for p in sorted(feed, key=lambda x: (plan.get(x["name"], (999, ""))[0], x["name"])):
            b = build_pkgs.pop(p["name"], None)
            seen.add(p["name"])
            d = plan.get(p["name"], (0, ""))[1]
            status = "ок" if not b or b["version"] == p["version"] else "обновится"
            rows.append({**p, "status": status, "build_version": b["version"] if b else "",
                         "build_state": state_of(p["name"]), "dir": d,
                         "stale": stale_of(p["name"], d),
                         "failed": failed_of(p["name"], d),
                         "source": source_view(p["name"], d)})
        for name, b in sorted(build_pkgs.items(), key=lambda kv: (plan.get(kv[0], (999, ""))[0], kv[0])):
            seen.add(name)
            d = plan.get(name, (0, ""))[1]
            rows.append({"name": name, "version": "", "arch": b["arch"], "depends": b.get("depends", ""),
                         "size": b.get("size", 0), "status": "новый", "build_version": b["version"],
                         "build_state": state_of(name), "dir": d,
                         "stale": stale_of(name, d),
                         "failed": failed_of(name, d),
                         "source": source_view(name, d)})
        for name in sorted(plan, key=lambda n: (plan[n][0], n)):
            if name in seen:
                continue
            seen.add(name)
            d = plan[name][1]
            rows.append({"name": name, "version": "", "arch": "", "depends": "", "size": 0,
                         "status": "не в фиде", "build_version": "", "build_state": state_of(name),
                         "dir": d, "stale": stale_of(name, d),
                         "failed": failed_of(name, d), "source": source_view(name, d)})
        for d in repo_dirs(farm):
            for name in makefile_packages(farm.repo / d / "Makefile") or [d]:
                if name in seen:
                    continue
                seen.add(name)
                rows.append({"name": name, "version": "", "arch": "", "depends": "", "size": 0,
                             "status": "не в сборке", "build_version": "", "build_state": "",
                             "dir": d, "stale": stale_of(name, d),
                         "failed": failed_of(name, d), "source": source_view(name, d)})
        rows.sort(key=lambda r: (plan.get(r["name"], (999, r.get("dir", "")))[0], r["name"]))
        current = None
        if stages and last:
            cur_dir = stages["current"]
            last_lines = self.payload_pkg_log(last["id"], cur_dir, 1)["lines"]
            current = {"dir": cur_dir, "last": last_lines[-1].strip() if last_lines else ""}
        return {"feed": flavor.feed, "packages": rows, "build": build, "current": current,
                "phase": phase, "last_status": last["status"] if last else None,
                "error": _build_error(farm, dict(last)) if last else "",
                "plan": {"total": len(farm.packages(flavor)), "running": stages is not None,
                         "current": 0 if not stages else 1,
                         "dir": stages["current"] if stages else ""}}

    def payload_pkg_log(self, build_id: int, pkg: str, lines: int = 80) -> dict:
        farm = config.load()
        path = farm.builds_dir / str(build_id) / "logs" / f"{pkg}.log"
        if not path.exists():
            return {"lines": [], "exists": False, "pkg": pkg}
        text = path.read_text(errors="replace").splitlines()[-lines:]
        return {"lines": text, "exists": True, "pkg": pkg}

    def payload_log(self, build_id: int) -> dict:
        farm = config.load()
        base = farm.builds_dir / str(build_id)
        path = base / "build.log"
        if not path.exists():
            return {"lines": [], "exists": False}
        lines = path.read_text(errors="replace").splitlines()[-MAX_LOG:]
        pkgdir = base / "logs"
        if pkgdir.exists():
            logs = sorted(pkgdir.glob("*.log"), key=lambda p: p.stat().st_mtime)
            if logs:
                cur = logs[-1]
                tail = cur.read_text(errors="replace").splitlines()[-120:]
                lines += ["", f"--- {cur.name} ---"] + tail
        try:
            conn = state.connect(farm.state_dir)
            row = conn.execute("select status from builds where id=?", (build_id,)).fetchone()
        except Exception:  # noqa: BLE001
            row = None
        if row and row["status"] in ("failed", "stopped"):
            reason = _build_error(farm, {"id": build_id, "status": row["status"]})
            if reason and not any(reason in line for line in lines[-5:]):
                lines += ["", f"--- причина: {reason} ---"]
        return {"lines": lines, "exists": True, "size": path.stat().st_size}

    # ---------- действия ----------

    def action_pull(self) -> dict:
        proc = subprocess.run(
            [sys.executable, str(PROJECT / "main.py"), "pull"],
            capture_output=True, text=True, timeout=180,
        )
        farm = config.load()
        # Кнопка «обновить всё»: после pull пересчитываем головы веток и
        # обновляем bare-кэши, иначе статусы «устарело» живут по старому кэшу.
        self._heads.clear()
        refs: list[tuple[str, str]] = []
        urls: list[str] = []
        for d in repo_dirs(farm):
            ref = ref_of(farm, d)
            url = str(ref.get("url") or "")
            branch = str(ref.get("branch") or "")
            if url and branch:
                refs.append((url, branch))
            if url and url not in urls:
                urls.append(url)

        def warm_branch(item: tuple[str, str]) -> None:
            try:
                self._branch_head(*item)
            except Exception:  # noqa: BLE001 — голова не обязана обновиться
                pass

        def warm_repo(url: str) -> None:
            try:
                repos.ensure(farm, url, ttl=0)
            except Exception:  # noqa: BLE001
                pass

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(warm_branch, sorted(set(refs))))
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(warm_repo, urls))
        return {
            "ok": proc.returncode == 0,
            "output": (proc.stdout + proc.stderr).strip(),
            "branches": len(set(refs)),
            "sources": len(urls),
        }

    def action_build(self, body: dict) -> dict:
        farm = config.load()
        flavor = data_flavor(body)
        args = [sys.executable, str(PROJECT / "main.py"), "build", "--flavor", flavor]
        if body.get("platform"):
            args += ["--platform", str(body["platform"])]
        want = body.get("only") or body.get("packages") or []
        if want:
            plan = _plan(farm, farm.flavor(flavor))
            all_dirs = repo_dirs(farm)
            dirs = []
            for item in want:
                item = str(item)
                d = plan.get(item, (0, ""))[1]
                if not d:
                    for dd in all_dirs:
                        if item in (makefile_packages(farm.repo / dd / "Makefile") or [dd]):
                            d = dd
                            break
                if d and d not in dirs:
                    dirs.append(d)
            if dirs:
                args += ["--only", *dirs]
        if body.get("skip_publish"):
            args += ["--no-publish"]
        log = farm.state_dir / "web-build.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "ab") as fh:
            fh.write(f"\n$ {' '.join(args)}\n".encode())
            fh.flush()
            subprocess.Popen(args, cwd=str(farm.repo), stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
        return {"started": True, "flavor": flavor, "log": str(log)}

    # ---------- платформа ----------

    OPS = {
        "feeds_update": ("обновить фиды", "./scripts/feeds update -a",
                         ["./scripts/feeds", "update", "-a"], False),
        "feeds_install": ("установить все пакеты фидов", "./scripts/feeds install -a",
                          ["./scripts/feeds", "install", "-a"], False),
        "feeds_list": ("список пакетов фидов", "./scripts/feeds list",
                       ["./scripts/feeds", "list"], True),
        "sdk_pull": ("обновить SDK", "git pull --ff-only",
                     ["git", "pull", "--ff-only"], False),
    }

    def payload_source(self, flavor_name: str, package: str) -> dict:
        farm = config.load()
        try:
            flavor = farm.flavor(flavor_name)
        except config.ConfigError as e:
            return {"error": str(e)}
        src = source_map(farm, flavor).get(package)
        if not src:
            return {"error": "пакет не из фида"}
        if not src.get("url"):
            return {"error": "собирается из самого репозитория"}
        # Показываем голову ветки, а не ручной пин: при роллинг-релизах
        # именно она попадает в сборку.
        plan = _plan(farm, flavor)
        directory = plan.get(package, (0, ""))[1]
        ref = ref_of(farm, directory) if directory else {}
        rev = src.get("commit_full") or src.get("commit") or ""
        if ref.get("branch") and ref.get("url"):
            head = self._branch_head(str(ref["url"]), str(ref["branch"]))
            if head:
                rev = head
        try:
            info = repos.info(farm, src["url"], rev)
        except repos.RepoError as e:
            return {"error": str(e)}
        return {**src, **info, "branch": str(ref.get("branch") or "")}

    def payload_platform(self, name: str) -> dict:
        farm = config.load()
        p = farm.platform(name)
        sdk = p.sdk
        cfg = sdk / ".config" if sdk else None
        text = cfg.read_text(errors="replace") if cfg and cfg.exists() else ""
        local = farm.project / "platforms.local.toml"
        ops = []
        for op, (title, cmd, argv, sync) in self.OPS.items():
            ok = bool(sdk and sdk.exists())
            if op == "sdk_pull":
                ok = ok and (sdk / ".git").exists()
            ops.append({"id": op, "title": title, "cmd": cmd, "sync": sync, "ok": ok})
        ops.append({"id": "image", "title": "собрать образ прошивки",
                    "cmd": f"make -j{farm.jobs} в image_tree", "sync": False,
                    "ok": bool(p.image_tree and p.image_tree.exists())})
        return {
            "name": p.name,
            "board": p.board,
            "target": p.target,
            "arch": p.arch,
            "release": p.release,
            "status": p.status,
            "sdk": str(sdk or ""),
            "sdk_ok": bool(sdk and sdk.exists()),
            "sdk_git": bool(sdk and (sdk / ".git").exists()),
            "feeds": str(p.feeds or ""),
            "extras": list(p.extras),
            "image_tree": str(p.image_tree or ""),
            "image_ok": bool(p.image_tree and p.image_tree.exists()),
            "config": text,
            "config_path": str(cfg or ""),
            "overrides": local.exists(),
            "ops": ops,
        }

    def _sdk_run(self, sdk: Path, cmd: list[str], timeout: int = 120):
        env = os.environ.copy()
        env["PATH"] = f"{sdk / 'staging_dir' / 'host' / 'bin'}:{env.get('PATH', '')}"
        env["LC_ALL"] = "C"
        return subprocess.run(cmd, cwd=sdk, env=env, capture_output=True, text=True, timeout=timeout)

    def payload_platform_feeds(self, name: str) -> dict:
        farm = config.load()
        sdk = farm.platform(name).sdk
        if not sdk or not (sdk / "scripts" / "feeds").exists():
            return {"error": "нет SDK"}
        proc = self._sdk_run(sdk, ["./scripts/feeds", "list", "-s"])
        feeds = []
        for line in proc.stdout.splitlines():
            parts = line.split(None, 3)
            if len(parts) < 4:
                continue
            fname, proto, rev, url = parts
            installed = 0
            fdir = sdk / "package" / "feeds" / fname
            if fdir.exists():
                installed = sum(1 for _ in fdir.iterdir())
            count = 0
            try:
                out = self._sdk_run(sdk, ["./scripts/feeds", "list", "-r", fname], timeout=60)
                count = sum(1 for l in out.stdout.splitlines() if l.strip())
            except subprocess.SubprocessError:
                pass
            feeds.append({"name": fname, "proto": proto, "revision": rev[:9], "url": url,
                          "packages": count, "installed": installed})
        return {"feeds": feeds}

    def payload_platform_packages(self, name: str, q: str = "") -> dict:
        farm = config.load()
        sdk = farm.platform(name).sdk
        if not sdk:
            return {"error": "нет SDK"}
        base = sdk / "package" / "feeds"
        rows = []
        if q:
            try:
                proc = self._sdk_run(sdk, ["./scripts/feeds", "search", q], timeout=90)
            except subprocess.SubprocessError as e:
                return {"error": str(e)}
            feed = ""
            for line in proc.stdout.splitlines():
                m = re.match(r"Search results in feed '([^']+)'", line)
                if m:
                    feed = m.group(1)
                    continue
                if not line.strip() or line.startswith("Search results"):
                    continue
                parts = re.split(r"\t+|\s{2,}", line.strip(), maxsplit=1)
                pname = parts[0]
                desc = parts[1] if len(parts) > 1 else ""
                rows.append({"feed": feed, "name": pname, "description": desc,
                             "installed": bool(base / feed / pname and (base / feed / pname).exists())})
                if len(rows) >= 300:
                    break
        else:
            if base.exists():
                for feed_dir in sorted(base.iterdir()):
                    if not feed_dir.is_dir():
                        continue
                    for pkg in sorted(feed_dir.iterdir()):
                        if pkg.name.startswith("."):
                            continue
                        rows.append({"feed": feed_dir.name, "name": pkg.name,
                                     "description": "", "installed": True})
                        if len(rows) >= 300:
                            break
                    if len(rows) >= 300:
                        break
        return {"packages": rows, "query": q}

    def action_platform_pkg(self, name: str, body: dict) -> dict:
        farm = config.load()
        sdk = farm.platform(name).sdk
        if not sdk:
            return {"ok": False, "error": "нет SDK"}
        conn = state.connect(farm.state_dir)
        busy = conn.execute("select id, flavor from builds where status='running'").fetchone()
        if busy and farm.flavors.get(busy["flavor"]) and farm.flavors[busy["flavor"]].sdk_platform == name:
            return {"ok": False, "error": f"идёт сборка #{busy['id']} — SDK занят"}
        action = str(body.get("action", ""))
        pkg = str(body.get("package", ""))
        feed = str(body.get("feed", ""))
        if not pkg:
            return {"ok": False, "error": "не указан пакет"}
        try:
            if action == "install":
                cmd = ["./scripts/feeds", "install"] + (["-p", feed] if feed else []) + [pkg]
            elif action == "uninstall":
                cmd = ["./scripts/feeds", "uninstall", pkg]
            else:
                return {"ok": False, "error": f"неизвестное действие {action}"}
            proc = self._sdk_run(sdk, cmd, timeout=120)
        except subprocess.SubprocessError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": proc.returncode == 0, "output": (proc.stdout + proc.stderr)[-8000:]}

    def action_platform_add(self, body: dict) -> dict:
        farm = config.load()
        name = str(body.get("name", "")).strip()
        if not config.NAME_RE.match(name):
            return {"ok": False, "error": "имя: строчные латинские буквы, цифры, - и _"}
        if name in farm.platforms:
            return {"ok": False, "error": f"платформа «{name}» уже есть"}
        source = str(body.get("source", "archive"))
        if source not in ("archive", "git"):
            return {"ok": False, "error": "источник: archive или git"}
        if source == "git" and not body.get("repo"):
            return {"ok": False, "error": "не указан git-репозиторий"}
        if not str(body.get("target") or ""):
            return {"ok": False, "error": "не выбран target"}

        log = farm.state_dir / "ops" / f"{name}-provision.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        args = [
            sys.executable, str(PROJECT / "main.py"), "provision",
            "--name", name,
            "--source", source,
            "--target", str(body["target"]),
            "--release", str(body.get("release") or "24.10.2"),
            "--board", str(body.get("board") or name),
            "--brands", ",".join(body.get("brands") or ["irzOS", "dnxOS"]),
            "--jobs", str(farm.jobs),
        ]
        if source == "git":
            args += ["--repo", str(body["repo"]), "--branch", str(body.get("branch") or "master")]
        with open(log, "ab") as fh:
            subprocess.Popen(args, cwd=str(farm.repo), stdout=fh, stderr=subprocess.STDOUT,
                             start_new_session=True)
        return {"started": True, "name": name, "log": str(log)}

    def action_platform_delete(self, name: str) -> dict:
        try:
            config.remove_platform(config.PROJECT, name)
        except config.ConfigError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    def action_platform_paths(self, name: str, body: dict) -> dict:
        extras = body.get("extras", "")
        if isinstance(extras, str):
            extras = [x.strip() for x in extras.split(",") if x.strip()]
        values = {
            "sdk": body.get("sdk", ""),
            "feeds": body.get("feeds", ""),
            "extras": extras,
            "image_tree": body.get("image_tree", ""),
        }
        path = config.save_platform(config.PROJECT, name, values)
        return {"ok": True, "saved": str(path)}

    def action_platform_config(self, name: str, body: dict) -> dict:
        farm = config.load()
        sdk = farm.platform(name).sdk
        if not sdk or not sdk.exists():
            return {"ok": False, "error": "нет SDK"}
        cfg = sdk / ".config"
        if cfg.exists():
            backup = sdk / f".config.bak.{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            backup.write_bytes(cfg.read_bytes())
        cfg.write_text(str(body.get("text", "")))
        return {"ok": True, "path": str(cfg)}

    def action_platform_op(self, name: str, body: dict) -> dict:
        farm = config.load()
        p = farm.platform(name)
        op = str(body.get("op", ""))
        if op == "image":
            if not p.image_tree or not p.image_tree.exists():
                return {"ok": False, "error": "не задан image_tree"}
            cmd = ["make", f"-j{farm.jobs}"]
            cwd = p.image_tree
        else:
            spec = self.OPS.get(op)
            if not spec:
                return {"ok": False, "error": f"неизвестная операция {op}"}
            if not p.sdk or not p.sdk.exists():
                return {"ok": False, "error": "нет SDK"}
            if op == "sdk_pull" and not (p.sdk / ".git").exists():
                return {"ok": False, "error": "SDK не git-репозиторий"}
            cmd = spec[2]
            cwd = p.sdk

        if op != "feeds_list":
            conn = state.connect(farm.state_dir)
            busy = conn.execute("select id, flavor from builds where status='running'").fetchone()
            if busy and farm.flavors.get(busy["flavor"]) and farm.flavors[busy["flavor"]].sdk_platform == name:
                return {"ok": False, "error": f"идёт сборка #{busy['id']} ({busy['flavor']}) — SDK занят"}

        env = os.environ.copy()
        if p.sdk:
            env["PATH"] = f"{p.sdk / 'staging_dir' / 'host' / 'bin'}:{env.get('PATH', '')}"
        env["LC_ALL"] = "C"

        specs = self.OPS.get(op)
        if specs and specs[3]:
            proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
            return {"ok": proc.returncode == 0, "output": (proc.stdout + proc.stderr)[-20000:]}

        log = farm.state_dir / "ops" / f"{name}-{op}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"$ {' '.join(cmd)}  (cwd {cwd})\n")
        with open(log, "a") as fh:
            proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=fh, stderr=subprocess.STDOUT,
                                    start_new_session=True)

        def wait_and_mark():
            code = proc.wait()
            with open(log, "a") as fh:
                fh.write(f"\nEXIT:{code}\n")

        threading.Thread(target=wait_and_mark, daemon=True).start()
        return {"ok": True, "started": True, "log": str(log), "pid": proc.pid}

    def payload_oplog(self, name: str, op: str) -> dict:
        farm = config.load()
        path = farm.state_dir / "ops" / f"{name}-{op}.log"
        if not path.exists():
            return {"exists": False, "lines": []}
        return {"exists": True, "lines": path.read_text(errors="replace").splitlines()[-300:]}

    def action_stop(self, body: dict) -> dict:
        farm = config.load()
        conn = state.connect(farm.state_dir)
        flavor = data_flavor(body)
        row = conn.execute(
            "select * from builds where flavor=? and status='running' order by id desc limit 1",
            (flavor,),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "нет идущей сборки"}
        pid = row["pid"] if "pid" in row.keys() else None
        if not pid:
            out = subprocess.run(["pgrep", "-f", f"farm/main.py build --flavor {flavor}"],
                                 capture_output=True, text=True)
            pid = int(out.stdout.split()[0]) if out.stdout.strip() else None
        if not pid:
            return {"ok": False, "error": "не найден процесс сборки"}
        try:
            pgid = os.getpgid(pid)
            os.killpg(pgid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except PermissionError:
            os.kill(pid, signal.SIGTERM)
        state.mark_stopped(conn, row["id"], datetime.now().astimezone().isoformat(timespec="seconds"))
        return {"ok": True, "build": row["id"], "pid": pid}

    def action_publish(self, body: dict) -> dict:
        build_id = int(body["build"])
        proc = subprocess.run(
            [sys.executable, str(PROJECT / "main.py"), "publish", "--build", str(build_id)],
            capture_output=True, text=True, timeout=600,
        )
        return {"ok": proc.returncode == 0, "output": (proc.stdout + proc.stderr).strip()}

    def action_config(self, query: dict) -> dict:
        flavor_name = query.get("flavor", ["irz"])[0]
        platform_name = query.get("platform", [""])[0]
        variant = query.get("variant", ["dist"])[0]
        configs = self._configs(config.load(), flavor_name, platform_name)
        if "error" in configs:
            return configs
        return {"text": configs.get(variant, ""), "buildbot": configs["buildbot"]}


def data_flavor(body: dict) -> str:
    return str(body.get("flavor") or "irz")


def _plan(farm, flavor) -> dict[str, tuple[int, str]]:
    """Пакет → (индекс каталога в порядке сборки, каталог)."""
    plan: dict[str, tuple[int, str]] = {}
    for i, d in enumerate(farm.packages(flavor)):
        names = makefile_packages(farm.repo / d / "Makefile") or [d]
        for n in names:
            plan[n] = (i, d)
    return plan


def _package_baselines(conn, flavor_name: str) -> dict[str, dict]:
    """Пакет → манифест последней успешной сборки, в которой он был.

    Для точечных сборок это разные сборки: иначе пакеты, не попавшие в
    последнюю, никогда бы не считались устаревшими. Если у flavor своих
    сборок нет, берётся сборка другого flavor: исходный код пакета общий,
    отличается только бренд.
    """
    rows = conn.execute(
        """select p.name as name,
                  max(case when b.flavor = ? then p.build_id end) as own_id,
                  max(p.build_id) as any_id
           from packages p join builds b on b.id = p.build_id
           where b.status = 'ok'
           group by p.name""",
        (flavor_name,),
    ).fetchall()
    manifests: dict[int, dict] = {}
    out: dict[str, dict] = {}
    for row in rows:
        build_id = row["own_id"] or row["any_id"]
        if build_id not in manifests:
            found = conn.execute("select manifest from builds where id=?", (build_id,)).fetchone()
            try:
                manifests[build_id] = json.loads(found["manifest"]) if found and found["manifest"] else {}
            except (TypeError, ValueError):
                manifests[build_id] = {}
        out[row["name"]] = manifests[build_id]
    return out


def _stale_reason(
    name: str,
    directory: str,
    built: dict | None,
    current: dict,
    changed: set[str] | None,
    shared: tuple[str, ...] = (),
) -> str:
    """Почему пакет надо пересобрать: пин источника или файлы в репозитории."""
    if built:
        old = str(built.get("source_commit") or "").lower()[:40]
        new = str((current or {}).get("commit_full") or "").lower()[:40]
        # В старых сборках коммит мог сохраниться коротким (7 символов).
        same = bool(old and new) and (old == new or old.startswith(new) or new.startswith(old))
        if old and new and not same:
            repo = (current or {}).get("repo") or "источник"
            return f"источник {repo} обновился: {old[:7]} → {new[:7]}"
    if changed and directory:
        hits = [
            path
            for path in changed
            if path == directory
            or path.startswith(directory + "/")
            or path in shared
        ]
        if hits:
            return "в репозитории изменения: " + ", ".join(sorted(hits)[:3])
    return ""


def _build_phase(farm, build: dict) -> str:
    """Фаза идущей сборки по её build.log: build → publish → done."""
    path = farm.builds_dir / str(build["id"]) / "build.log"
    if not path.exists():
        return ""
    try:
        lines = path.read_text(errors="replace").splitlines()[-300:]
    except OSError:
        return ""
    if any("опубликовано в" in line for line in lines):
        return "done"
    if any("собрано" in line and "манифест" in line for line in lines):
        return "publish"
    return "build"


def _looks_like_error(text: str) -> bool:
    low = text.lower()
    return (
        "farm:" in low
        or "ошибка" in low
        or "не прошла" in low
        or "***" in text
        or "error" in low
        or "нет каталога" in low
    )


def _last_error_line(lines: list[str]) -> str:
    for line in reversed(lines):
        text = line.strip()
        if text and not text.startswith("$ ") and _looks_like_error(text):
            return text[:300]
    return ""


def _failed_targets(farm, build: dict, plan: dict) -> set[str]:
    """Каталоги/пакеты, которые должна была собрать упавшая сборка."""
    raw = build.get("targets") or ""
    if raw:
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            data = str(raw).split()
        if isinstance(data, list):
            return {str(x).strip() for x in data if str(x).strip()}
    # Старые сборки не хранили targets: берём --only из web-build.log.
    shared = Path(getattr(farm, "state_dir", "")) / "web-build.log"
    lines: list[str] = []
    if shared.exists():
        try:
            lines = shared.read_text(errors="replace").splitlines()
        except OSError:
            pass
    marker = f"build #{build.get('id')} "
    pos = -1
    for i, line in enumerate(lines):
        if marker in line:
            pos = i
    for i in range(pos - 1, -1, -1):
        line = lines[i].strip()
        if not line.startswith("$ "):
            continue
        try:
            cmd = shlex.split(line[2:])
        except ValueError:
            continue
        if "--only" in cmd:
            out: set[str] = set()
            for token in cmd[cmd.index("--only") + 1:]:
                if token.startswith("-"):
                    break
                out.add(token)
            if out:
                return out
        break
    # Последний шанс: каталог, на котором оборвалась сборка.
    path = farm.builds_dir / str(build.get("id")) / "build.log"
    if path.exists():
        try:
            tail = path.read_text(errors="replace").splitlines()[-200:]
        except OSError:
            tail = []
        for line in reversed(tail):
            m = re.search(r"\[(\d+)/(\d+)\] (\S+)", line)
            if m:
                return {m.group(3)}
    return set()


def _build_error(farm, build: dict) -> str:
    """Короткая причина упавшей/остановленной сборки для главной страницы."""
    if not build:
        return ""
    status = build.get("status")
    if status == "stopped":
        return "сборка остановлена"
    if status != "failed":
        return ""
    path = farm.builds_dir / str(build["id"]) / "build.log"
    if path.exists():
        try:
            reason = _last_error_line(path.read_text(errors="replace").splitlines()[-120:])
        except OSError:
            reason = ""
        if reason:
            return reason
    # Старые сборки писали ошибку процесса только в web-build.log.
    shared = Path(getattr(farm, "state_dir", "")) / "web-build.log"
    if shared.exists():
        try:
            lines = shared.read_text(errors="replace").splitlines()
        except OSError:
            lines = []
        marker = f"build #{build['id']} "
        start = 0
        for i, line in enumerate(lines):
            if marker in line:
                start = i
        return _last_error_line(lines[start:])
    return ""


def _progress(farm, build: dict, total_dirs: int) -> dict | None:
    """Что собрано и что собирается — по строкам [i/n] из build.log."""
    path = farm.builds_dir / str(build["id"]) / "build.log"
    if not path.exists():
        return None
    try:
        lines = path.read_text(errors="replace").splitlines()[-500:]
    except OSError:
        return None
    dirs: list[str] = []
    total = 0
    for line in lines:
        m = re.search(r"\[(\d+)/(\d+)\] (\S+)", line)
        if m:
            dirs.append(m.group(3))
            total = int(m.group(2))
        m2 = re.search(r"пакетов к сборке: (\d+)", line)
        if m2:
            total = int(m2.group(1))
    if not dirs:
        return None
    return {
        "done": set(dirs[:-1]),
        "current": dirs[-1],
        "total": total,
        "full": total == total_dirs,
    }


def _last_dir_index(farm, builds) -> tuple[int, int, str] | None:
    """Последний [i/n] dir из лога последней сборки (running или упавшей)."""
    for b in builds:
        if b["status"] == "ok":
            return None
        if b["status"] not in ("running", "failed"):
            continue
        path = farm.builds_dir / str(b["id"]) / "build.log"
        if not path.exists():
            continue
        try:
            lines = path.read_text(errors="replace").splitlines()[-300:]
        except OSError:
            continue
        for line in reversed(lines):
            m = re.search(r"\[(\d+)/(\d+)\] (\S+)", line)
            if m:
                return int(m.group(1)), int(m.group(2)), m.group(3)
    return None


def _live_progress(farm, build: dict) -> dict:
    path = farm.builds_dir / str(build["id"]) / "build.log"
    out: dict = {"elapsed": 0, "idle": 0, "current": 0, "total": 0, "package": ""}
    try:
        started = datetime.fromisoformat(build["started"]).timestamp()
        out["elapsed"] = max(0, int(time.time() - started))
    except ValueError:
        pass
    if not path.exists():
        return out
    try:
        lines = path.read_text(errors="replace").splitlines()[-200:]
    except OSError:
        return out
    for line in reversed(lines):
        m = re.search(r"\[(\d+)/(\d+)\] (\S+)", line)
        if m:
            out.update(current=int(m.group(1)), total=int(m.group(2)), package=m.group(3))
            break
    # вывод пакета идёт в logs/<каталог>.log, build.log молчит всё время сборки
    stamp = path
    if out["package"]:
        pkg_log = path.parent / "logs" / f"{out['package']}.log"
        if pkg_log.exists():
            stamp = pkg_log
    out["idle"] = max(0, int(time.time() - stamp.stat().st_mtime))
    return out


def _build_row(row) -> dict:
    try:
        d = dict(row)
    except (TypeError, ValueError):
        return {}
    return {k: d.get(k) for k in ("id", "flavor", "platform", "started", "finished", "status", "release", "published")}


class Handler(BaseHTTPRequestHandler):
    server_version = "ipk-farm/0.1"

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    # ---------- ответы ----------

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def json(self, data, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False, default=_json_default).encode(), "application/json; charset=utf-8")

    def error(self, message: str, code: int = 400) -> None:
        self.json({"error": message}, code)

    # ---------- маршруты ----------

    def do_GET(self) -> None:
        url = urlparse(self.path)
        path = url.path
        q = parse_qs(url.query)
        try:
            if path == "/" or path == "/index.html":
                return self.static("index.html")
            if path.startswith("/static/"):
                return self.static(path[len("/static/"):])
            if path == "/api/state":
                return self.json(self.app.payload_state())
            if path == "/api/packages":
                return self.json(self.app.payload_packages(q.get("flavor", ["irz"])[0]))
            if path == "/api/config":
                return self.json(self.app.action_config(q))
            if path == "/platform/new":
                return self.static("new.html")
            if path.startswith("/build/"):
                return self.static("build.html")
            if path.startswith("/platform/"):
                return self.static("platform.html")
            if path.startswith("/api/platform/"):
                parts = path[len("/api/platform/"):].split("/")
                name = parts[0]
                if len(parts) == 1:
                    return self.json(self.app.payload_platform(name))
                if parts[1] == "oplog":
                    return self.json(self.app.payload_oplog(name, q.get("op", [""])[0]))
                if parts[1] == "feeds":
                    return self.json(self.app.payload_platform_feeds(name))
                if parts[1] == "packages":
                    return self.json(self.app.payload_platform_packages(name, q.get("q", [""])[0]))
            if path == "/api/source":
                return self.json(self.app.payload_source(
                    q.get("flavor", ["irz"])[0], q.get("package", [""])[0]
                ))
            if path == "/api/log":
                return self.json(self.app.payload_pkg_log(
                    int(q.get("build", ["0"])[0]),
                    q.get("pkg", [""])[0],
                    int(q.get("lines", ["80"])[0]),
                ))
            if path.startswith("/api/builds/") and path.endswith("/log"):
                return self.json(self.app.payload_log(int(path.split("/")[3])))
            if path.startswith("/api/builds/"):
                return self.json(self.build_detail(int(path.rsplit("/", 1)[1])))
            if path == "/api/feed":
                return self.feed_file(q)
            return self.error("не найдено", 404)
        except Exception as e:  # noqa: BLE001
            return self.error(f"{type(e).__name__}: {e}", 500)

    def do_POST(self) -> None:
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}") if length else {}
        try:
            if url.path == "/api/pull":
                return self.json(self.app.action_pull())
            if url.path == "/api/build":
                return self.json(self.app.action_build(body))
            if url.path == "/api/publish":
                return self.json(self.app.action_publish(body))
            if url.path == "/api/stop":
                return self.json(self.app.action_stop(body))
            if url.path == "/api/platforms":
                return self.json(self.app.action_platform_add(body))
            if url.path.startswith("/api/platform/"):
                parts = url.path[len("/api/platform/"):].split("/")
                if len(parts) == 2:
                    name, action = parts
                    if action == "paths":
                        return self.json(self.app.action_platform_paths(name, body))
                    if action == "config":
                        return self.json(self.app.action_platform_config(name, body))
                    if action == "op":
                        return self.json(self.app.action_platform_op(name, body))
                    if action == "delete":
                        return self.json(self.app.action_platform_delete(name))
                    if action == "pkg":
                        return self.json(self.app.action_platform_pkg(name, body))
            return self.error("не найдено", 404)
        except Exception as e:  # noqa: BLE001
            return self.error(f"{type(e).__name__}: {e}", 500)

    def build_detail(self, build_id: int) -> dict:
        farm = config.load()
        path = farm.builds_dir / str(build_id) / "manifest.json"
        if not path.exists():
            return {"id": build_id, "exists": False}
        manifest = json.loads(path.read_text())
        manifest["exists"] = True
        return manifest

    def feed_file(self, q: dict) -> None:
        farm = config.load()
        flavor = q.get("flavor", ["irz"])[0]
        kind = q.get("kind", ["dist"])[0]
        configs = self.app._configs(farm, flavor)
        if "error" in configs:
            return self.error(configs["error"], 503)
        text = configs.get(kind, "")
        self._send(200, text.encode(), "text/plain; charset=utf-8", {
            "Content-Disposition": f'attachment; filename="{kind}feeds.conf"'
        })

    def static(self, name: str) -> None:
        path = (STATIC / name).resolve()
        if not str(path).startswith(str(STATIC)) or not path.exists():
            return self.error("не найдено", 404)
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
        }.get(path.suffix, "application/octet-stream")
        self._send(200, path.read_bytes(), ctype)


def serve(host: str = "127.0.0.1", port: int = 8099) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.app = App(host, port)  # type: ignore[attr-defined]
    print(f"ipk farm: http://{host}:{port}/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    serve()
