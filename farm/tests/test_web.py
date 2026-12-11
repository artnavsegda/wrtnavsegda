"""Веб-слой: разбор фида и план сборки (без HTTP)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from farm import config, web


class FeedIndexTest(unittest.TestCase):
    def test_parse(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "Packages"
            p.write_text(
                "Package: halo\nVersion: 0.1-r1\nArchitecture: all\n"
                "Depends: lighttpd, ttyd\nInstalled-Size: 1234\n\n"
                "Package: arm-only\nVersion: 1.4.85-r1\nArchitecture: arm_cortex-a7\n"
            )
            rows = web._feed_index(p)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["name"], "halo")
            self.assertEqual(rows[0]["depends"], "lighttpd, ttyd")
            self.assertEqual(rows[0]["size"], 1234)
            self.assertEqual(rows[1]["arch"], "arm_cortex-a7")

    def test_missing(self):
        self.assertEqual(web._feed_index(Path("/nonexistent/Packages")), [])


class ProgressTest(unittest.TestCase):
    def _farm(self, tmp: str, text: str) -> SimpleNamespace:
        base = Path(tmp) / "builds" / "5"
        base.mkdir(parents=True)
        (base / "build.log").write_text(text)
        return SimpleNamespace(builds_dir=Path(tmp) / "builds", state_dir=Path(tmp))

    def test_full_build(self):
        with tempfile.TemporaryDirectory() as d:
            farm = self._farm(d, "[18:00:00] пакетов к сборке: 15\n[18:00:01] [1/15] aurora\n[18:01:00] [2/15] halo\n")
            p = web._progress(farm, {"id": 5}, 15)
            self.assertEqual(p["done"], {"aurora"})
            self.assertEqual(p["current"], "halo")
            self.assertTrue(p["full"])

    def test_point_build(self):
        with tempfile.TemporaryDirectory() as d:
            farm = self._farm(d, "[18:00:00] пакетов к сборке: 1\n[18:00:01] [1/1] halo-mod-dash-gauge\n")
            p = web._progress(farm, {"id": 5}, 15)
            self.assertEqual(p["done"], set())
            self.assertEqual(p["current"], "halo-mod-dash-gauge")
            self.assertFalse(p["full"])

    def test_no_log(self):
        with tempfile.TemporaryDirectory() as d:
            farm = SimpleNamespace(builds_dir=Path(d) / "builds")
            self.assertIsNone(web._progress(farm, {"id": 99}, 15))


class BuildPhaseTest(unittest.TestCase):
    def test_phase_from_log(self):
        with tempfile.TemporaryDirectory() as d:
            farm = SimpleNamespace(builds_dir=Path(d))
            (Path(d) / "5").mkdir()
            log = Path(d) / "5" / "build.log"

            self.assertEqual(web._build_phase(farm, {"id": 5}), "")
            log.write_text("[10:00:00] [1/1] halo\n")
            self.assertEqual(web._build_phase(farm, {"id": 5}), "build")
            log.write_text("[10:00:00] [1/1] halo\n[10:01:00] собрано 1 пакетов; манифест /x\n")
            self.assertEqual(web._build_phase(farm, {"id": 5}), "publish")
            log.write_text(
                "[10:00:00] [1/1] halo\n[10:01:00] собрано 1 пакетов; манифест /x\n"
                "[10:01:01] опубликовано в /var/www/html/opkg/halo\n"
            )
            self.assertEqual(web._build_phase(farm, {"id": 5}), "done")


class FailedTargetsTest(unittest.TestCase):
    def test_stored_targets(self):
        farm = SimpleNamespace(state_dir=Path("/nonexistent"), builds_dir=Path("/nonexistent"))
        self.assertEqual(
            web._failed_targets(farm, {"id": 1, "targets": '["aurora", "halo"]'}, {}),
            {"aurora", "halo"},
        )

    def test_targets_from_web_build_log(self):
        with tempfile.TemporaryDirectory() as d:
            farm = SimpleNamespace(state_dir=Path(d), builds_dir=Path(d))
            (Path(d) / "web-build.log").write_text(
                "$ python3 farm/main.py build --flavor irz --platform r50 --only aurora x y\n"
                "[10:00:00] build #16 · irz/irzOS · r50\n"
                "farm: нет каталога в репозитории: x, y\n"
            )
            self.assertEqual(
                web._failed_targets(farm, {"id": 16, "targets": None}, {}),
                {"aurora", "x", "y"},
            )


class BuildErrorTest(unittest.TestCase):
    def test_error_from_log(self):
        with tempfile.TemporaryDirectory() as d:
            farm = SimpleNamespace(builds_dir=Path(d), state_dir=Path(d))
            (Path(d) / "7").mkdir()
            log = Path(d) / "7" / "build.log"
            log.write_text("[10:00:00] feeds update/install\n$ make package/x\nfarm: нет каталога в репозитории: x\n")

            self.assertEqual(web._build_error(farm, {"id": 7, "status": "ok"}), "")
            self.assertEqual(web._build_error(farm, {"id": 7, "status": "stopped"}), "сборка остановлена")
            self.assertEqual(
                web._build_error(farm, {"id": 7, "status": "failed"}),
                "farm: нет каталога в репозитории: x",
            )

    def test_error_falls_back_to_web_build_log(self):
        with tempfile.TemporaryDirectory() as d:
            farm = SimpleNamespace(builds_dir=Path(d), state_dir=Path(d))
            (Path(d) / "16").mkdir()
            (Path(d) / "16" / "build.log").write_text(
                "[10:00:00] feeds update/install\nInstalling package 'x' from halo\n"
            )
            (Path(d) / "web-build.log").write_text(
                "$ farm/main.py build --only aurora\n"
                "[10:00:00] build #15 · irz\n"
                "$ farm/main.py build --only x y\n"
                "[10:00:00] build #16 · irz\nfarm: нет каталога в репозитории: y\n"
            )
            self.assertEqual(
                web._build_error(farm, {"id": 16, "status": "failed"}),
                "farm: нет каталога в репозитории: y",
            )


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.farm = config.load()

    def test_irz_plan(self):
        plan = web._plan(self.farm, self.farm.flavors["irz"])
        self.assertIn("halo", plan)
        self.assertIn("halo-preview", plan)
        self.assertEqual(plan["halo"][1], "halo")
        self.assertEqual(plan["halo-preview"][1], "halo")  # оба из каталога halo
        self.assertEqual(plan["zenith-uc"][1], "horizon-uc")
        self.assertIn("opkg-repository", plan)
        self.assertNotIn("hello", plan)

    def test_donyx_plan(self):
        plan = web._plan(self.farm, self.farm.flavors["donyx"])
        self.assertIn("halo-mod-dash-webgl", plan)
        self.assertNotIn("aurora", plan)

    def test_indices_follow_feed_packages(self):
        flavor = self.farm.flavors["irz"]
        dirs = self.farm.packages(flavor)
        plan = web._plan(self.farm, flavor)
        for name, (idx, d) in plan.items():
            self.assertEqual(dirs[idx], d)


class PullRefreshTest(unittest.TestCase):
    def test_pull_clears_cache_and_warms_sources(self):
        app = web.App("127.0.0.1", 0)
        app._heads[("old", "branch")] = (0.0, "deadbeef")
        proc = SimpleNamespace(returncode=0, stdout="ok", stderr="")
        with mock.patch.object(web.subprocess, "run", return_value=proc), \
             mock.patch.object(web, "repo_dirs", return_value=["halo"]), \
             mock.patch.object(web, "ref_of", return_value={"url": "git@x:y.git", "branch": "split"}), \
             mock.patch.object(web.repos, "ensure") as ensure, \
             mock.patch.object(web.App, "_branch_head", autospec=True) as head:
            out = app.action_pull()

        self.assertTrue(out["ok"])
        self.assertEqual(out["branches"], 1)
        self.assertEqual(out["sources"], 1)
        self.assertEqual(app._heads, {})
        head.assert_called()
        ensure.assert_called_once()


class StaleReasonTest(unittest.TestCase):
    CURRENT = {"repo": "split", "commit_full": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}

    def test_unchanged(self):
        built = {"source_commit": self.CURRENT["commit_full"]}
        self.assertEqual(
            web._stale_reason("halo", "halo", built, self.CURRENT, {"farm/web.py"}), ""
        )

    def test_source_pin_changed(self):
        built = {"source_commit": "a" * 40}
        reason = web._stale_reason("halo", "halo", built, self.CURRENT, {"farm/web.py"})
        self.assertIn("источник split", reason)
        self.assertIn("aaaaaaa", reason)

    def test_short_commit_is_the_same_commit(self):
        built = {"source_commit": self.CURRENT["commit_full"][:7]}
        self.assertEqual(
            web._stale_reason("halo", "halo", built, self.CURRENT, {"farm/web.py"}), ""
        )

    def test_short_commit_differs(self):
        built = {"source_commit": "ccccccc"}
        reason = web._stale_reason("halo", "halo", built, self.CURRENT, {"farm/web.py"})
        self.assertIn("ccccccc", reason)

    def test_directory_changed(self):
        built = {"source_commit": self.CURRENT["commit_full"]}
        reason = web._stale_reason(
            "halo", "halo", built, self.CURRENT, {"halo/Makefile", "farm/web.py"}
        )
        self.assertIn("halo/Makefile", reason)

    def test_shared_include_changed(self):
        built = {"source_commit": self.CURRENT["commit_full"]}
        reason = web._stale_reason(
            "halo-mod-x", "halo-mod-x", built, self.CURRENT, {"halo.mk"}, ("halo.mk",)
        )
        self.assertIn("halo.mk", reason)

    def test_unknown_diff_does_not_mark(self):
        built = {"source_commit": self.CURRENT["commit_full"]}
        self.assertEqual(web._stale_reason("halo", "halo", built, self.CURRENT, None), "")

    def test_built_without_commit_still_checks_repo(self):
        reason = web._stale_reason(
            "aurora", "aurora", {}, {"repo": "vue3"}, {"aurora/Makefile"}
        )
        self.assertIn("aurora/Makefile", reason)


class PackagesMergeTest(unittest.TestCase):
    def test_planned_package_is_not_duplicated(self):
        """Пакет из плана, которого нет в фиде и сборке, показывается один раз."""
        flavor = SimpleNamespace(name="irz", feed="halo", packages=Path("/nonexistent"))
        farm = SimpleNamespace(
            repo=Path("/nonexistent"),
            publish_root=Path("/nonexistent"),
            state_dir=Path("/nonexistent"),
            flavor=lambda _name: flavor,
            packages=lambda _flavor: ["halo-pronto"],
        )

        def fake_makefile_packages(path: Path):
            return ["halo-pronto"] if "halo-pronto" in str(path) else ["other"]

        with mock.patch.object(web.config, "load", return_value=farm), \
             mock.patch.object(web.state, "connect", return_value=object()), \
             mock.patch.object(web.state, "last_build", return_value=None), \
             mock.patch.object(web, "_package_baselines", return_value={}), \
             mock.patch.object(web, "_feed_index", return_value=[]), \
             mock.patch.object(web, "source_map", return_value={}), \
             mock.patch.object(web, "repo_dirs", return_value=["halo-pronto", "other"]), \
             mock.patch.object(web, "makefile_packages", side_effect=fake_makefile_packages):
            rows = web.App("127.0.0.1", 0).payload_packages("irz")["packages"]

        names = [r["name"] for r in rows]
        self.assertEqual(names.count("halo-pronto"), 1, names)
        self.assertEqual(names.count("other"), 1, names)
        self.assertEqual(rows[0]["status"], "не в фиде")


if __name__ == "__main__":
    unittest.main()
