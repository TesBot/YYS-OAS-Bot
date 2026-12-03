"""让设备上的 minitouch / atx-agent 可用：随包自带的二进制 + 预置 uiautomator2 缓存。

引擎缺 minitouch 时会自己联网下载（走 GitHub / tool.appetizer.io），
国内网络经常直接失败，任务就崩在下载上。这里做两件事：
  1. 起任务前把安装包里的二进制推到 /data/local/tmp 并拉起进程；
  2. 启动时把二进制塞进 uiautomator2 的缓存目录，
     这样即使引擎自己走安装流程，也能命中缓存、不再联网。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSET_DIR = ROOT / "assets" / "minitouch"
REMOTE = "/data/local/tmp/minitouch"
URL_TEMPLATE = ("https://github.com/openatx/stf-binaries/raw/0.3.0/"
                "node_modules/@devicefarmer/minitouch-prebuilt/prebuilt/{abi}/bin/minitouch")
ABIS = ("x86_64", "x86", "armeabi-v7a", "arm64-v8a")

ASSET_DIR_U2 = ROOT / "assets" / "u2"
ATX_REMOTE = "/data/local/tmp/atx-agent"
ATX_VERSION = "0.10.0"
# uiautomator2 的映射：arm64 设备也下发 armv7 的包
ATX_VARIANT = {"x86_64": "linux_386", "x86": "linux_386",
               "arm64-v8a": "linux_armv7", "armeabi-v7a": "linux_armv7"}


def atx_url(abi: str) -> str:
    variant = ATX_VARIANT.get(abi, "linux_386")
    return ("https://github.com/openatx/atx-agent/releases/download/"
            f"{ATX_VERSION}/atx-agent_{ATX_VERSION}_{variant}.tar.gz")


def atx_tar(abi: str):
    variant = ATX_VARIANT.get(abi, "linux_386")
    path = ASSET_DIR_U2 / f"atx-agent_{ATX_VERSION}_{variant}.tar.gz"
    return path if path.is_file() and path.stat().st_size > 0 else None


def atx_binary(abi: str):
    """tar.gz 里只有一个 atx-agent，解到 assets/u2 下缓存，避免每次解压。"""
    tar = atx_tar(abi)
    if tar is None:
        return None
    # 解到用户目录而不是安装目录：程序装在 Program Files 时那里不可写
    cache_dir = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "YYJio" / "cache"
    out = cache_dir / f"atx-agent-{abi}"
    if out.is_file() and out.stat().st_size > 0:
        return out
    try:
        import tarfile
        with tarfile.open(tar, "r:gz") as tf:
            member = next((m for m in tf.getmembers()
                           if m.isfile() and m.name.split("/")[-1] == "atx-agent"), None)
            if member is None:
                return None
            data = tf.extractfile(member).read()
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            if os.name != "nt":
                out.chmod(0o755)
        return out
    except Exception as exc:  # noqa: BLE001
        _log(f"解压 atx-agent 失败：{exc}")
        return None


def _log(msg: str) -> None:
    try:
        print(f"[minitouch] {msg}", flush=True)
    except Exception:  # noqa: BLE001
        pass


def _adb() -> str:
    """优先用随运行时带的 adb，和引擎用的同一个。"""
    candidates = [
        Path(sys.prefix) / "Lib" / "site-packages" / "adbutils" / "binaries" / "adb.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "YYJio" / "runtime" / "python" / "Lib"
        / "site-packages" / "adbutils" / "binaries" / "adb.exe",
    ]
    for one in candidates:
        if one.is_file():
            return str(one)
    found = shutil.which("adb")
    return found or "adb"


def _run(args: list[str], timeout: float = 30.0) -> tuple[int, str]:
    kwargs: dict = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        res = subprocess.run(args, capture_output=True, timeout=timeout, **kwargs)
    except Exception as exc:  # noqa: BLE001
        return 1, str(exc)
    out = (res.stdout or b"") + (res.stderr or b"")
    return res.returncode, out.decode("utf-8", "replace").strip()


def local_bin(abi: str) -> Path | None:
    path = ASSET_DIR / f"minitouch-{abi}"
    return path if path.is_file() and path.stat().st_size > 0 else None


def device_abi(serial: str) -> str:
    code, out = _run([_adb(), "-s", serial, "shell", "getprop", "ro.product.cpu.abi"])
    abi = out.strip().splitlines()[-1].strip() if out.strip() else ""
    if abi in ABIS:
        return abi
    if abi.startswith("arm64"):
        return "arm64-v8a"
    if abi.startswith("arm"):
        return "armeabi-v7a"
    if abi in ("x86_64", "x86"):
        return abi
    return "x86_64"


def remote_size(serial: str) -> int:
    code, out = _run([_adb(), "-s", serial, "shell", f"stat -c %s {REMOTE} 2>/dev/null"])
    try:
        return int(out.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return 0


def running(serial: str) -> bool:
    code, out = _run([_adb(), "-s", serial, "shell", "ps -A 2>/dev/null | grep -c minitouch"])
    try:
        return int(out.strip().splitlines()[-1] or 0) > 0
    except Exception:  # noqa: BLE001
        return False


def ensure_binary(serial: str) -> bool:
    """确保 /data/local/tmp/minitouch 存在且大小对（同大小视为已就绪）。"""
    abi = device_abi(serial)
    src = local_bin(abi)
    if src is None:
        _log(f"安装包里没有 {abi} 的二进制")
        return False
    want = src.stat().st_size
    if remote_size(serial) == want:
        return True
    tmp = REMOTE + ".new"
    code, out = _run([_adb(), "-s", serial, "push", str(src), tmp], timeout=120)
    if code != 0:
        _log(f"推送失败：{out[:200]}")
        return False
    _run([_adb(), "-s", serial, "shell", f"chmod 755 {tmp} && mv -f {tmp} {REMOTE}"])
    return remote_size(serial) == want


def atx_remote_size(serial: str) -> int:
    code, out = _run([_adb(), "-s", serial, "shell", f"stat -c %s {ATX_REMOTE} 2>/dev/null"])
    try:
        return int(out.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return 0


def ensure_atx_agent(serial: str) -> bool:
    """把内置的 atx-agent 推到设备上：u2 启动时会做版本校验，有二进制就不再联网。"""
    abi = device_abi(serial)
    src = atx_binary(abi)
    if src is None:
        _log(f"安装包里没有 {abi} 的 atx-agent")
        return False
    want = src.stat().st_size
    if atx_remote_size(serial) == want:
        return True
    tmp = ATX_REMOTE + ".new"
    code, out = _run([_adb(), "-s", serial, "push", str(src), tmp], timeout=180)
    if code != 0:
        _log(f"推送 atx-agent 失败：{out[:200]}")
        return False
    _run([_adb(), "-s", serial, "shell", f"chmod 755 {tmp} && mv -f {tmp} {ATX_REMOTE}"])
    ok = atx_remote_size(serial) == want
    if ok:
        _log(f"已把 atx-agent 推到设备（{abi}）")
    return ok


def start_if_needed(serial: str) -> bool:
    if running(serial):
        return True
    _run([_adb(), "-s", serial, "shell",
          f"nohup {REMOTE} -n minitouch >/dev/null 2>&1 &"])
    return running(serial)


def ensure(serial: str) -> dict:
    state = {"serial": serial}
    try:
        state["abi"] = device_abi(serial)
        state["binary"] = ensure_binary(serial)
        state["atx_agent"] = ensure_atx_agent(serial)
        state["running"] = start_if_needed(serial) if state["binary"] else False
    except Exception as exc:  # noqa: BLE001
        state["error"] = str(exc)
        state["running"] = False
    return state


def cache_path(abi: str) -> Path:
    """与 uiautomator2 的 init.gen_cachepath 保持一致的文件路径。"""
    url = URL_TEMPLATE.format(abi=abi)
    name = url.split("/")[-1]
    digest = hashlib.sha224(url.encode()).hexdigest()[:10]
    return Path(os.path.expanduser("~")) / ".uiautomator2" / "cache" / f"{name}-{digest}" / name


def seed_cache() -> int:
    """把内置二进制放进 u2 缓存，避免引擎自己联网下载。"""
    done = 0
    for abi in ABIS:
        src = local_bin(abi)
        if src is None:
            continue
        try:
            dest = cache_path(abi)
            if dest.is_file() and dest.stat().st_size == src.stat().st_size:
                done += 1
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            done += 1
        except Exception:  # noqa: BLE001
            continue
    # atx-agent 的 tgz 也塞进 u2 缓存：u2 装 agent 时会先查缓存，命中就不联网
    for abi in ABIS:
        tar = atx_tar(abi)
        if tar is None:
            continue
        try:
            digest = hashlib.sha224(atx_url(abi).encode()).hexdigest()[:10]
            name = tar.name
            dest = (Path(os.path.expanduser("~")) / ".uiautomator2" / "cache"
                    / f"{name}-{digest}" / name)
            if dest.is_file() and dest.stat().st_size == tar.stat().st_size:
                done += 1
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tar, dest)
            done += 1
        except Exception:  # noqa: BLE001
            continue
    if done:
        _log(f"已内置 {done} 份 u2 资源（minitouch / atx-agent），不会联网下载")
    return done


def probe(serial: str) -> dict:
    """诊断用：看看设备上现在有没有、跑没跑。"""
    return {"serial": serial, "abi": device_abi(serial),
            "remote_size": remote_size(serial), "running": running(serial),
            "atx_size": atx_remote_size(serial)}
