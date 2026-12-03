"""一键安装 SDP 设备的 WinUSB 驱动（等价于跑一遍 Zadig，但无人值守）。

原理：Zadig 当年装的那套驱动包是「libwdi 生成的 INF + 自签名目录」，
驱动本体用的是 Windows 自带的 in-box winusb.sys。所以把这个包原样搬走，
再把它那张自签证书装进系统的 Root / TrustedPublisher 信任库，Windows 就会接受。

驱动包（随 exe 打包在 driver/ 下）：
    SP_Blank_RT_Family.inf   设备专用 INF（VID_1FC9&PID_0135）
    SP_Blank_RT_Family.cat   签名目录（libwdi 自签）
    stadia-sdp.cer           对应证书（公钥，无私人密钥）

需要管理员权限：写驱动库、写证书信任库都要。
"""
import json
import subprocess
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000
CERT_STORES = ("Root", "TrustedPublisher")


def _run(cmd, timeout=180):
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            creationflags=CREATE_NO_WINDOW, errors="replace")
    except FileNotFoundError:
        return 127, f"找不到命令：{cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"命令超时：{' '.join(cmd)}"
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip()


def install(driver_dir, result_path=None, bind=True, log=None):
    say = log or (lambda m: print(m))
    root = Path(driver_dir)
    inf = root / "SP_Blank_RT_Family.inf"
    cat = root / "SP_Blank_RT_Family.cat"
    cer = root / "stadia-sdp.cer"

    missing = [p.name for p in (inf, cat, cer) if not p.exists()]
    steps = []
    if missing:
        msg = "缺少驱动包文件：" + ", ".join(missing)
        say(msg)
        _write(result_path, {"ok": False, "error": msg, "steps": steps})
        return 2

    say(f"驱动包目录：{root}")
    for store in CERT_STORES:
        rc, out = _run(["certutil", "-addstore", "-f", store, str(cer)])
        ok = rc == 0
        steps.append({"step": f"cert:{store}", "ok": ok, "rc": rc, "out": out})
        say(f"  证书 -> {store}：{'成功' if ok else '失败'}（rc={rc}）")
        if not ok:
            say(f"    {out.splitlines()[0] if out else ''}")

    cmd = ["pnputil", "/add-driver", str(inf)]
    if bind:
        cmd.append("/install")
    rc, out = _run(cmd)
    ok = rc == 0
    steps.append({"step": "pnputil", "ok": ok, "rc": rc, "out": out})
    say(f"  安装驱动包：{'成功' if ok else '失败'}（rc={rc}）")
    for line in (out.splitlines()[:6] if out else []):
        say(f"    {line}")

    overall = all(s["ok"] for s in steps)
    if overall:
        say("完成。请拔掉手柄重新插一次，让设备重新枚举并绑定 WinUSB。")
    else:
        say("有步骤失败；若不是管理员运行，请用管理员身份重试。")
    _write(result_path, {"ok": overall, "admin": _is_admin(), "steps": steps})
    return 0 if overall else 2


def _is_admin():
    try:
        import ctypes
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:  # noqa: BLE001
        return False


def _write(path, payload):
    if not path:
        return
    try:
        Path(path).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
