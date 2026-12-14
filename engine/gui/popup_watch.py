# This Python file uses the following encoding: utf-8
"""挂机等待期间处理邀请弹窗：独立进程，父进程退出就结束。"""

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for item in (str(ROOT), str(ROOT / "gui")):
    if item not in sys.path:
        sys.path.insert(0, item)

import popup_guard  # noqa: E402
from custom_click_runner import build_device  # noqa: E402


def _parent_alive(pid: int) -> bool:
    if pid <= 0:
        return True
    try:
        import psutil
        return psutil.pid_exists(pid)
    except Exception:
        return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--interval", type=float, default=3.0)
    parser.add_argument("--parent", type=int, default=0)
    args = parser.parse_args()
    try:
        device = build_device(args.config)
    except Exception:
        return 0
    guard = popup_guard.InviteGuard(device, args.config)
    while True:
        if not _parent_alive(args.parent):
            return 0
        guard.check()
        time.sleep(max(0.5, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
