"""TDD tests for v5.1 self-adapting Blizzard snapshot schedule."""

from __future__ import annotations

import unittest

from ah_flipper.storage import infer_optimal_watch_minute


class TestAutoScheduleV51(unittest.TestCase):
  def test_infers_minute_plus_2_from_blizzard_last_modified(self) -> None:
    headers = [
      "Mon, 28 Dec 2026 19:15:05 GMT",
      "Mon, 28 Dec 2026 20:15:05 GMT",
      "Mon, 28 Dec 2026 21:15:28 GMT",
    ]
    self.assertEqual(infer_optimal_watch_minute(headers, buffer_minutes=2), 17)

  def test_wraps_around_hour_boundary_cleanly(self) -> None:
    headers = [
      "Mon, 28 Dec 2026 19:59:10 GMT",
      "Mon, 28 Dec 2026 20:59:20 GMT",
    ]
    self.assertEqual(infer_optimal_watch_minute(headers, buffer_minutes=2), 1)

  def test_falls_back_when_no_valid_headers(self) -> None:
    self.assertEqual(infer_optimal_watch_minute([], buffer_minutes=2, fallback=4), 4)
    self.assertEqual(infer_optimal_watch_minute(["invalid"], buffer_minutes=2, fallback=4), 4)


if __name__ == "__main__":
  unittest.main()
