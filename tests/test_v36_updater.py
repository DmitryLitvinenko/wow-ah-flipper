"""TDD tests for v3.6 Git auto-updater module and server integration."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

from ah_flipper.updater import apply_update, check_for_updates


def _fake_runner_factory(responses: dict[tuple[str, ...], tuple[int, str, str]]):
  calls: list[list[str]] = []

  def runner(cmd, cwd=None, capture_output=True, text=True, timeout=None, check=False):
    calls.append(list(cmd))
    # Match longest prefix in responses
    key = tuple(cmd)
    if key in responses:
      rc, out, err = responses[key]
      return subprocess.CompletedProcess(cmd, rc, out, err)
    for k, (rc, out, err) in responses.items():
      if tuple(cmd[: len(k)]) == k:
        return subprocess.CompletedProcess(cmd, rc, out, err)
    return subprocess.CompletedProcess(cmd, 0, "", "")

  return runner, calls


class TestUpdater(unittest.TestCase):
  def test_check_for_updates_up_to_date(self) -> None:
    runner, calls = _fake_runner_factory({
      ("git", "rev-parse", "--abbrev-ref", "HEAD"): (0, "main\n", ""),
      ("git", "rev-parse", "--short", "HEAD"): (0, "abc1234\n", ""),
      ("git", "fetch", "origin", "--tags", "--quiet"): (0, "", ""),
      ("git", "rev-parse", "--verify", "origin/main"): (0, "abc1234deadbeef\n", ""),
      ("git", "rev-list", "--count", "HEAD..origin/main"): (0, "0\n", ""),
      ("git", "rev-list", "--count", "origin/main..HEAD"): (0, "0\n", ""),
      ("git", "rev-parse", "--short", "origin/main"): (0, "abc1234\n", ""),
      ("git", "describe", "--tags", "--abbrev=0", "origin/main"): (0, "v3.6.0\n", ""),
      ("git", "status", "--porcelain"): (0, "?? data/market.db\n", ""),
    })
    res = check_for_updates(Path("/tmp/repo"), runner=runner, fetch=True)
    self.assertEqual(res["status"], "up_to_date")
    self.assertFalse(res["update_available"])
    self.assertEqual(res["behind_count"], 0)
    self.assertEqual(res["current_commit"], "abc1234")
    self.assertEqual(res["latest_tag"], "v3.6.0")
    self.assertFalse(res["dirty"])
    self.assertTrue(any(c[:2] == ["git", "fetch"] for c in calls))

  def test_check_for_updates_available(self) -> None:
    runner, _ = _fake_runner_factory({
      ("git", "rev-parse", "--abbrev-ref", "HEAD"): (0, "main\n", ""),
      ("git", "rev-parse", "--short", "HEAD"): (0, "111aaaa\n", ""),
      ("git", "fetch", "origin", "--tags", "--quiet"): (0, "", ""),
      ("git", "rev-parse", "--verify", "origin/main"): (0, "222bbbbdeadbeef\n", ""),
      ("git", "rev-list", "--count", "HEAD..origin/main"): (0, "2\n", ""),
      ("git", "rev-list", "--count", "origin/main..HEAD"): (0, "0\n", ""),
      ("git", "rev-parse", "--short", "origin/main"): (0, "222bbbb\n", ""),
      ("git", "log", "--oneline", "HEAD..origin/main", "-n", "5"): (
        0,
        "222bbbb Add chart scale\n111cccc Fix updater\n",
        "",
      ),
      ("git", "describe", "--tags", "--abbrev=0", "origin/main"): (0, "v3.6.0\n", ""),
      ("git", "status", "--porcelain"): (0, "", ""),
    })
    res = check_for_updates(Path("/tmp/repo"), runner=runner, fetch=True)
    self.assertEqual(res["status"], "update_available")
    self.assertTrue(res["update_available"])
    self.assertEqual(res["behind_count"], 2)
    self.assertEqual(res["remote_commit"], "222bbbb")
    self.assertEqual(len(res["commits"]), 2)

  def test_check_for_updates_offline_error(self) -> None:
    runner, _ = _fake_runner_factory({
      ("git", "rev-parse", "--abbrev-ref", "HEAD"): (0, "main\n", ""),
      ("git", "rev-parse", "--short", "HEAD"): (0, "111aaaa\n", ""),
      ("git", "fetch", "origin", "--tags", "--quiet"): (128, "", "Could not resolve host: github.com"),
    })
    res = check_for_updates(Path("/tmp/repo"), runner=runner, fetch=True)
    self.assertEqual(res["status"], "error")
    self.assertFalse(res["update_available"])
    self.assertIn("github.com", res["error"])

  def test_apply_update_refuses_dirty_tree(self) -> None:
    runner, calls = _fake_runner_factory({
      ("git", "rev-parse", "--abbrev-ref", "HEAD"): (0, "main\n", ""),
      ("git", "rev-parse", "--short", "HEAD"): (0, "111aaaa\n", ""),
      ("git", "fetch", "origin", "--tags", "--quiet"): (0, "", ""),
      ("git", "rev-parse", "--verify", "origin/main"): (0, "222bbbb\n", ""),
      ("git", "rev-list", "--count", "HEAD..origin/main"): (0, "1\n", ""),
      ("git", "rev-list", "--count", "origin/main..HEAD"): (0, "0\n", ""),
      ("git", "rev-parse", "--short", "origin/main"): (0, "222bbbb\n", ""),
      ("git", "log", "--oneline", "HEAD..origin/main", "-n", "5"): (0, "222bbbb Update\n", ""),
      ("git", "describe", "--tags", "--abbrev=0", "origin/main"): (0, "v3.6.0\n", ""),
      ("git", "status", "--porcelain"): (0, " M desktop/backend/server.py\n", ""),
    })
    res = apply_update(Path("/tmp/repo"), runner=runner)
    self.assertFalse(res["ok"])
    self.assertEqual(res["status"], "dirty")
    self.assertFalse(any(c[:2] == ["git", "pull"] for c in calls))

  def test_apply_update_pulls_and_rebuilds_ui_when_ui_changed(self) -> None:
    runner, calls = _fake_runner_factory({
      ("git", "rev-parse", "--abbrev-ref", "HEAD"): (0, "main\n", ""),
      ("git", "rev-parse", "--short", "HEAD"): (0, "111aaaa\n", ""),
      ("git", "rev-parse", "HEAD"): (0, "111aaaa0000\n", ""),
      ("git", "fetch", "origin", "--tags", "--quiet"): (0, "", ""),
      ("git", "rev-parse", "--verify", "origin/main"): (0, "222bbbb0000\n", ""),
      ("git", "rev-list", "--count", "HEAD..origin/main"): (0, "1\n", ""),
      ("git", "rev-list", "--count", "origin/main..HEAD"): (0, "0\n", ""),
      ("git", "rev-parse", "--short", "origin/main"): (0, "222bbbb\n", ""),
      ("git", "log", "--oneline", "HEAD..origin/main", "-n", "5"): (0, "222bbbb UI update\n", ""),
      ("git", "describe", "--tags", "--abbrev=0", "origin/main"): (0, "v3.6.0\n", ""),
      ("git", "status", "--porcelain"): (0, "", ""),
      ("git", "pull", "--ff-only", "origin", "main"): (0, "Fast-forward\n", ""),
      ("git", "diff", "--name-only", "111aaaa0000..HEAD"): (0, "desktop/ui/src/App.tsx\n", ""),
      ("npm", "run", "build"): (0, "built in 2.1s\n", ""),
    })
    logs: list[str] = []
    res = apply_update(Path("/tmp/repo"), runner=runner, log_fn=logs.append)
    self.assertTrue(res["ok"])
    self.assertEqual(res["status"], "updated")
    self.assertTrue(res["ui_rebuilt"])
    self.assertTrue(any(c[:2] == ["git", "pull"] for c in calls))
    self.assertTrue(any(c == ["npm", "run", "build"] for c in calls))
    self.assertTrue(len(logs) >= 2)

  def test_apply_update_skips_ui_build_when_only_python_changed(self) -> None:
    runner, calls = _fake_runner_factory({
      ("git", "rev-parse", "--abbrev-ref", "HEAD"): (0, "main\n", ""),
      ("git", "rev-parse", "--short", "HEAD"): (0, "111aaaa\n", ""),
      ("git", "rev-parse", "HEAD"): (0, "111aaaa0000\n", ""),
      ("git", "fetch", "origin", "--tags", "--quiet"): (0, "", ""),
      ("git", "rev-parse", "--verify", "origin/main"): (0, "222bbbb0000\n", ""),
      ("git", "rev-list", "--count", "HEAD..origin/main"): (0, "1\n", ""),
      ("git", "rev-list", "--count", "origin/main..HEAD"): (0, "0\n", ""),
      ("git", "rev-parse", "--short", "origin/main"): (0, "222bbbb\n", ""),
      ("git", "log", "--oneline", "HEAD..origin/main", "-n", "5"): (0, "222bbbb Backend fix\n", ""),
      ("git", "describe", "--tags", "--abbrev=0", "origin/main"): (0, "v3.6.0\n", ""),
      ("git", "status", "--porcelain"): (0, "", ""),
      ("git", "pull", "--ff-only", "origin", "main"): (0, "Fast-forward\n", ""),
      ("git", "diff", "--name-only", "111aaaa0000..HEAD"): (0, "ah_flipper/analytics.py\n", ""),
    })
    res = apply_update(Path("/tmp/repo"), runner=runner)
    self.assertTrue(res["ok"])
    self.assertEqual(res["status"], "updated")
    self.assertFalse(res["ui_rebuilt"])
    self.assertFalse(any(c == ["npm", "run", "build"] for c in calls))


if __name__ == "__main__":
  unittest.main()
