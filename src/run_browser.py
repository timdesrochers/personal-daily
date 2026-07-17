#!/usr/bin/env python3
"""Run headless Chrome until the requested artifact is complete, without orphan processes."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def _stop(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=3)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=3)


def _dom_ready(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 100:
        return False
    text = path.read_text(encoding="utf-8", errors="replace")
    return 'id="qa-json"' in text and 'data-ready="true"' in text and "</html>" in text


def _pdf_ready(path: Path, previous_size: int, stable_checks: int) -> tuple[bool, int, int]:
    if not path.is_file():
        return False, 0, 0
    size = path.stat().st_size
    stable_checks = stable_checks + 1 if size > 1000 and size == previous_size else 0
    valid_header = path.read_bytes()[:4] == b"%PDF" if size >= 4 else False
    return valid_header and stable_checks >= 3, size, stable_checks


def capture(*, mode: str, chrome: Path, url: str, profile: Path, output: Path, timeout: float, log: Path | None = None) -> dict[str, object]:
    profile.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        output.unlink()
    command = [
        str(chrome),
        "--headless",
        "--disable-gpu",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-sync",
        "--metrics-recording-only",
        "--no-first-run",
        "--no-pdf-header-footer",
        "--allow-file-access-from-files",
        "--host-resolver-rules=MAP * 0.0.0.0",
        f"--user-data-dir={profile}",
    ]
    stdout_handle = None
    log_handle = None
    if mode == "dom":
        command.extend(["--virtual-time-budget=5000", "--dump-dom", url])
        stdout_handle = output.open("wb")
    else:
        command.extend(["--run-all-compositor-stages-before-draw", "--virtual-time-budget=5000", f"--print-to-pdf={output}", url])
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        log_handle = log.open("wb")
    process = subprocess.Popen(command, stdout=stdout_handle or subprocess.DEVNULL, stderr=log_handle, start_new_session=True)
    deadline = time.monotonic() + timeout
    previous_size = 0
    stable_checks = 0
    ready = False
    try:
        while time.monotonic() < deadline:
            time.sleep(0.1)
            if stdout_handle:
                stdout_handle.flush()
            if mode == "dom":
                ready = _dom_ready(output)
            else:
                ready, previous_size, stable_checks = _pdf_ready(output, previous_size, stable_checks)
            if ready:
                break
            return_code = process.poll()
            if return_code is not None:
                if mode == "dom":
                    ready = _dom_ready(output)
                else:
                    ready, previous_size, stable_checks = _pdf_ready(output, previous_size, 3)
                if not ready:
                    raise RuntimeError(f"Chrome exited with status {return_code} before {mode} output was ready")
                break
        if not ready:
            raise RuntimeError(f"Chrome did not finish {mode} output within {timeout:g} seconds")
    finally:
        if stdout_handle:
            stdout_handle.close()
        _stop(process)
        if log_handle:
            log_handle.close()
    return {"status": "READY", "mode": mode, "output": str(output), "bytes": output.stat().st_size}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("dom", "pdf"))
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args(argv)
    try:
        result = capture(mode=args.mode, chrome=args.chrome, url=args.url, profile=args.profile, output=args.output, timeout=args.timeout, log=args.log)
        print(json.dumps(result))
    except (OSError, RuntimeError) as exc:
        print(json.dumps({"status": "ERROR", "detail": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
