"""TDD tests for v3.5.0 Live In-App Console Drawer (detached watch, log tailing, clear)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from ah_flipper.storage import MarketStorage
from desktop.backend import server as srv_mod


class TestV35LiveConsoleLogs(unittest.TestCase):
  def setUp(self) -> None:
    self.tmp = tempfile.TemporaryDirectory()
    self.db_path = Path(self.tmp.name) / "market.db"
    self.log_path = Path(self.tmp.name) / "data" / "watch.log"
    self.log_path.parent.mkdir(parents=True, exist_ok=True)
    self.storage = MarketStorage(self.db_path)

    self.svc = srv_mod.FlipperService.__new__(srv_mod.FlipperService)
    self.svc.settings = SimpleNamespace(
      region="eu", ruleset_id=1, house_id=113, client_id="", client_secret=""
    )
    self.svc.storage = self.storage
    self.svc._cache_lock = srv_mod.threading.Lock()
    self.svc._history_cache = {}
    self.svc._swings_cache = {}
    self.svc._anomalies_cache = {}
    self.svc._patterns_cache = {}
    self.svc._blizz_client = None
    self.svc._meta_inflight = set()
    self.svc._meta_lock = srv_mod.threading.Lock()
    self.svc._catalog_syncing = False

  def tearDown(self) -> None:
    self.tmp.cleanup()

  def test_get_logs_tail_and_clear_logs(self) -> None:
    with patch.object(srv_mod, "WATCH_LOG_PATH", self.log_path):
      # Missing file returns empty list cleanly
      res0 = self.svc.get_logs(tail=50)
      self.assertEqual(res0["lines"], [])

      # Write 80 lines, request tail=20
      self.log_path.write_text(
        "\n".join(f"[2026-12-20 16:00:{i:02d}] Line {i}" for i in range(80)) + "\n",
        encoding="utf-8",
      )
      res = self.svc.get_logs(tail=20)
      self.assertEqual(len(res["lines"]), 20)
      self.assertIn("Line 79", res["lines"][-1])
      self.assertIn("Line 60", res["lines"][0])

      # Clear logs
      clr = self.svc.clear_logs()
      self.assertTrue(clr["ok"])
      self.assertEqual(self.svc.get_logs(tail=20)["lines"], [])

  def test_launch_watch_background_detached_unbuffered(self) -> None:
    with (
      patch.object(srv_mod, "ROOT_DIR", Path(self.tmp.name)),
      patch.object(srv_mod, "WATCH_LOG_PATH", self.log_path),
      patch.object(self.svc, "get_status", return_value={"watch_running": False}),
      patch.object(srv_mod.subprocess, "Popen") as mock_popen,
    ):
      mock_proc = MagicMock(pid=42424)
      mock_popen.return_value = mock_proc
      res = self.svc.launch_watch_console(minute=4, background=True)
      self.assertTrue(res["ok"])
      self.assertEqual(res["pid"], 42424)
      mock_popen.assert_called_once()
      args, kwargs = mock_popen.call_args
      cmd = args[0]
      self.assertIn("-u", cmd)
      self.assertIn("cli.py", cmd)
      self.assertIn("watch", cmd)
      self.assertTrue(kwargs.get("start_new_session"))
      self.assertIn("Watch console STARTED", self.log_path.read_text(encoding="utf-8"))

  def test_read_appended_log_lines_tracks_offset_and_truncation(self) -> None:
    self.log_path.write_text("line1\nline2\n", encoding="utf-8")
    lines, offset = srv_mod.read_appended_log_lines(self.log_path, 0)
    self.assertEqual(lines, ["line1", "line2"])
    self.assertGreater(offset, 0)

    # Append 1 new line
    with self.log_path.open("a", encoding="utf-8") as fh:
      fh.write("line3\n")
    lines2, offset2 = srv_mod.read_appended_log_lines(self.log_path, offset)
    self.assertEqual(lines2, ["line3"])
    self.assertGreater(offset2, offset)

    # Truncate file -> offset resets cleanly and reads new content
    self.log_path.write_text("fresh\n", encoding="utf-8")
    lines3, offset3 = srv_mod.read_appended_log_lines(self.log_path, offset2)
    self.assertEqual(lines3, ["fresh"])
    self.assertLess(offset3, offset2)


if __name__ == "__main__":
  unittest.main()
