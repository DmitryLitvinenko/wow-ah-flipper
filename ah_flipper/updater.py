"""Git-based self-updater for AH Flipper Desktop."""

from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ah_flipper import __version__


def _run_cmd(
  runner: Callable[..., subprocess.CompletedProcess],
  cmd: list[str],
  cwd: Path,
  timeout: int = 15,
) -> subprocess.CompletedProcess:
  try:
    return runner(
      cmd,
      cwd=str(cwd),
      capture_output=True,
      text=True,
      timeout=timeout,
      check=False,
    )
  except Exception as exc:
    return subprocess.CompletedProcess(cmd, 1, "", str(exc))


def _is_dirty(porcelain_output: str) -> bool:
  for raw_line in porcelain_output.splitlines():
    line = raw_line.rstrip()
    if not line:
      continue
    # Ignore untracked files inside data/ (local DB, logs, locks)
    if line.startswith("?? "):
      rel = line[3:].strip()
      if rel.startswith("data/") or rel == "data":
        continue
    return True
  return False


def check_for_updates(
  repo_dir: Path,
  runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
  fetch: bool = True,
) -> dict[str, Any]:
  """Check if the remote Git branch has newer commits than local HEAD."""
  checked_at = datetime.now(timezone.utc).isoformat()
  branch_proc = _run_cmd(runner, ["git", "rev-parse", "--abbrev-ref", "HEAD"], repo_dir)
  branch = branch_proc.stdout.strip() or "main"

  head_proc = _run_cmd(runner, ["git", "rev-parse", "--short", "HEAD"], repo_dir)
  current_commit = head_proc.stdout.strip()

  base: dict[str, Any] = {
    "status": "up_to_date",
    "update_available": False,
    "branch": branch,
    "remote_ref": f"origin/{branch}",
    "current_version": __version__,
    "current_commit": current_commit,
    "remote_commit": current_commit,
    "latest_tag": "",
    "behind_count": 0,
    "ahead_count": 0,
    "dirty": False,
    "commits": [],
    "checked_at": checked_at,
    "error": "",
  }

  if fetch:
    fetch_proc = _run_cmd(runner, ["git", "fetch", "origin", "--tags", "--quiet"], repo_dir, timeout=15)
    if fetch_proc.returncode != 0:
      err = (fetch_proc.stderr or fetch_proc.stdout or "git fetch failed").strip()
      base["status"] = "error"
      base["error"] = err
      return base

  remote_ref = f"origin/{branch}"
  verify_proc = _run_cmd(runner, ["git", "rev-parse", "--verify", remote_ref], repo_dir)
  if verify_proc.returncode != 0:
    fallback_ref = "origin/main"
    fallback_proc = _run_cmd(runner, ["git", "rev-parse", "--verify", fallback_ref], repo_dir)
    if fallback_proc.returncode != 0:
      base["status"] = "error"
      base["error"] = f"Remote ref {remote_ref} not found"
      return base
    remote_ref = fallback_ref
  base["remote_ref"] = remote_ref

  behind_proc = _run_cmd(runner, ["git", "rev-list", "--count", f"HEAD..{remote_ref}"], repo_dir)
  ahead_proc = _run_cmd(runner, ["git", "rev-list", "--count", f"{remote_ref}..HEAD"], repo_dir)
  try:
    behind = int(behind_proc.stdout.strip() or "0")
  except ValueError:
    behind = 0
  try:
    ahead = int(ahead_proc.stdout.strip() or "0")
  except ValueError:
    ahead = 0

  remote_short_proc = _run_cmd(runner, ["git", "rev-parse", "--short", remote_ref], repo_dir)
  remote_commit = remote_short_proc.stdout.strip() or current_commit

  tag_proc = _run_cmd(runner, ["git", "describe", "--tags", "--abbrev=0", remote_ref], repo_dir)
  latest_tag = tag_proc.stdout.strip() if tag_proc.returncode == 0 else ""

  commits: list[str] = []
  if behind > 0:
    log_proc = _run_cmd(runner, ["git", "log", "--oneline", f"HEAD..{remote_ref}", "-n", "5"], repo_dir)
    if log_proc.returncode == 0:
      commits = [ln.strip() for ln in log_proc.stdout.splitlines() if ln.strip()]

  status_proc = _run_cmd(runner, ["git", "status", "--porcelain"], repo_dir)
  dirty = _is_dirty(status_proc.stdout)

  base.update(
    {
      "status": "update_available" if behind > 0 else "up_to_date",
      "update_available": behind > 0,
      "remote_commit": remote_commit,
      "latest_tag": latest_tag,
      "behind_count": behind,
      "ahead_count": ahead,
      "dirty": dirty,
      "commits": commits,
    }
  )
  return base


def apply_update(
  repo_dir: Path,
  runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
  log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
  """Fast-forward pull from origin and rebuild desktop UI if UI files changed."""
  def _log(msg: str) -> None:
    if log_fn:
      log_fn(msg)

  info = check_for_updates(repo_dir, runner=runner, fetch=True)
  if info["status"] == "error":
    return {"ok": False, "status": "error", "error": info["error"], "info": info}
  if not info["update_available"]:
    return {
      "ok": True,
      "status": "up_to_date",
      "ui_rebuilt": False,
      "restarting": False,
      "message": "Already up to date",
      "info": info,
    }
  if info["dirty"]:
    return {
      "ok": False,
      "status": "dirty",
      "error": "Working tree has uncommitted local changes. Commit or stash them before updating.",
      "info": info,
    }

  old_head = _run_cmd(runner, ["git", "rev-parse", "HEAD"], repo_dir).stdout.strip()
  remote_branch = info["remote_ref"].split("/", 1)[-1]
  _log(f"[Updater] Pulling {info['behind_count']} new commit(s) from origin/{remote_branch}...")

  pull_proc = _run_cmd(
    runner,
    ["git", "pull", "--ff-only", "origin", remote_branch],
    repo_dir,
    timeout=30,
  )
  if pull_proc.returncode != 0:
    err = (pull_proc.stderr or pull_proc.stdout or "git pull --ff-only failed").strip()
    _log(f"[Updater] Pull failed: {err}")
    return {"ok": False, "status": "error", "error": err}

  new_commit = _run_cmd(runner, ["git", "rev-parse", "--short", "HEAD"], repo_dir).stdout.strip()
  diff_proc = _run_cmd(runner, ["git", "diff", "--name-only", f"{old_head}..HEAD"], repo_dir)
  changed_files = [ln.strip() for ln in diff_proc.stdout.splitlines() if ln.strip()]
  ui_changed = any(f.startswith("desktop/ui/") for f in changed_files)

  ui_rebuilt = False
  if ui_changed:
    _log("[Updater] UI files changed — rebuilding frontend (npm run build)...")
    ui_dir = repo_dir / "desktop" / "ui"
    build_proc = _run_cmd(runner, ["npm", "run", "build"], ui_dir, timeout=120)
    if build_proc.returncode != 0:
      err = (build_proc.stderr or build_proc.stdout or "npm run build failed").strip()
      _log(f"[Updater] UI build failed: {err}")
      return {
        "ok": False,
        "status": "build_error",
        "error": err,
        "new_commit": new_commit,
      }
    ui_rebuilt = True
    _log("[Updater] Frontend rebuilt successfully.")

  _log(f"[Updater] Updated to {new_commit}. Restarting Desktop API...")
  return {
    "ok": True,
    "status": "updated",
    "new_commit": new_commit,
    "ui_rebuilt": ui_rebuilt,
    "restarting": True,
    "changed_files_count": len(changed_files),
    "message": f"Updated to {new_commit}",
  }
