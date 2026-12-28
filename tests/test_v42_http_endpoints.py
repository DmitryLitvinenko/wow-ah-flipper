"""In-process HTTP handler tests for v4.0 endpoints (/api/actions, /api/app/update/check, /api/app/notifications)."""

from __future__ import annotations

import io
import json
import unittest
from unittest.mock import patch

import desktop.backend.server as srv


def _dispatch(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
  if srv.SERVICE is None:
    srv.SERVICE = srv.FlipperService()
  handler = srv.FlipperHTTPHandler.__new__(srv.FlipperHTTPHandler)
  handler.path = path
  handler.command = method
  handler.request_version = "HTTP/1.1"
  raw = json.dumps(body).encode("utf-8") if body is not None else b""
  handler.headers = {"Content-Length": str(len(raw))}
  handler.rfile = io.BytesIO(raw)
  handler.wfile = io.BytesIO()
  captured: dict = {"status": 200, "payload": {}}

  def fake_send_json(payload, status=200):
    captured["status"] = int(status)
    captured["payload"] = payload

  handler._send_json = fake_send_json  # type: ignore[method-assign]
  if method == "GET":
    handler.do_GET()
  else:
    handler.do_POST()
  return captured["status"], captured["payload"]


class TestV4HttpEndpoints(unittest.TestCase):
  def test_update_check_endpoint_returns_error_status_cleanly(self) -> None:
    if srv.SERVICE is None:
      srv.SERVICE = srv.FlipperService()
    with patch.object(
      srv.SERVICE,
      "check_app_update",
      return_value={"status": "error", "update_available": False, "error": "offline"},
    ):
      status, data = _dispatch("GET", "/api/app/update/check?force=1")
    self.assertEqual(status, 200)
    self.assertEqual(data["status"], "error")
    self.assertFalse(data["update_available"])

  def test_actions_endpoint_returns_expected_shape(self) -> None:
    status, data = _dispatch("GET", "/api/actions?lang=ru")
    self.assertEqual(status, 200)
    self.assertIn("buy", data)
    self.assertIn("my_lots", data)
    self.assertIn("win_rates", data)
    self.assertIn("summary", data)
    self.assertIsInstance(data["buy"], list)
    self.assertIsInstance(data["my_lots"], list)

  def test_notifications_toggle_endpoint(self) -> None:
    status, res = _dispatch("POST", "/api/app/notifications", {"enabled": False})
    self.assertEqual(status, 200)
    self.assertTrue(res["ok"])
    self.assertFalse(res["notifications_enabled"])


if __name__ == "__main__":
  unittest.main()
