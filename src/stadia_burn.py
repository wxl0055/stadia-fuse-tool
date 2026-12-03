#!/usr/bin/env python3
"""Stadia 手柄熔断工具（Windows 原生 GUI）

一次性烧掉 i.MX RT1060 的 FIELD_RETURN eFuse，让手柄进入 field return 状态。
原理与仓库 nxp-sdp-overrun 相同：向 SDP 设备发一条 2047 字节的 HID 输出报告，
触发 BootROM 的 3 字节缓冲区溢出，接管 EP0 回调后烧熔丝并复位。

Windows 上的关键点：ROM 的 SDP 设备没有中断 OUT 端点，主机侧走的是控制传输
SET_REPORT（0x21/0x09，wValue=0x02FF，报告 ID 在数据里）。hidapi 在 Linux 上
也是这么发的；Windows 的 hidclass 会拦截，所以这里改用 WinUSB + pyusb 直接发。
"""
import argparse
import ctypes
import hashlib
import json
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import payload_data

APP_TITLE = "Stadia 手柄熔断工具"
SDP_VID_PID = "VID_1FC9&PID_0135"
OEM_VID_PID = "VID_18D1&PID_9400"
BURN_TIMEOUT = 15

# ---------- 状态 ----------
S_NONE = "none"
S_OEM = "oem"
S_SDP_HID = "sdp_hid"       # 在 SDP，但驱动是 HIDClass（需要 Zadig 换成 WinUSB）
S_SDP_SP = "sdp_sp"         # 在 SDP，尚未熔断
S_SDP_FR = "sdp_fr"         # 在 SDP，已经熔断
S_SDP_BAD = "sdp_bad"       # 在 SDP 且是 WinUSB，但读不到产品名


def resource_path(name):
    """定位随包资源（driver/ 等）：打包后取 _MEIPASS，源码运行时向上找仓库根。"""
    meipass = getattr(sys, "_MEIPASS", None)
    base = Path(meipass) if meipass else Path(__file__).resolve().parent
    candidates = [base / name]
    if not meipass:
        candidates += [base.parent / name, base.parent.parent / name]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def load_backend():
    """定位 libusb-1.0.dll：打包后优先用 exe 内自带的。"""
    import usb.backend.libusb1

    candidates = [resource_path("libusb-1.0.dll")]
    try:
        import libusb_package
        candidates.append(Path(libusb_package.get_library_path()))
    except Exception:  # noqa: BLE001
        pass

    last = None
    for path in candidates:
        if not path.exists():
            continue
        try:
            backend = usb.backend.libusb1.get_backend(find_library=lambda _n, p=str(path): p)
            if backend is not None:
                return backend
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise RuntimeError(f"找不到可用的 libusb-1.0.dll（{last}）")


def find_sdp(backend):
    import usb.core
    try:
        return usb.core.find(idVendor=0x1FC9, idProduct=0x0135, backend=backend)
    except Exception:  # noqa: BLE001
        return None


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:  # noqa: BLE001
        return False


def relaunch_elevated(extra_args):
    """用管理员身份重新拉起自己；返回是否成功发起。"""
    if getattr(sys, "frozen", False):
        exe = sys.executable
        params = list(extra_args)
    else:
        exe = sys.executable
        params = [str(Path(__file__).resolve())] + list(extra_args)
    cmdline = subprocess.list2cmdline(params)
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, cmdline, None, 1)
    except Exception:  # noqa: BLE001
        return False
    return rc > 32  # >32 才是成功


def run_cleanup(result_path=None, log=None, match="VID_1FC9&PID_0135"):
    """删除匹配的 devnode，刷新 Windows 缓存的设备名。执行完把结果写成 JSON。"""
    import devclean

    say = log or emit
    admin = is_admin()
    items = devclean.list_devnodes(match)
    results = []
    for item in items:
        ok, msg = devclean.remove_devnode(item["instance"])
        results.append({"instance": item["instance"], "ok": ok, "msg": msg,
                        "friendly": item.get("friendly", "")})
        say(f"  {'OK  ' if ok else 'FAIL'} {item['instance']}  {msg}"
            f"{'  (' + item['friendly'] + ')' if item.get('friendly') else ''}")

    payload = {"admin": admin, "results": results}
    if result_path:
        try:
            Path(result_path).write_text(json.dumps(payload, ensure_ascii=False),
                                         encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    if not admin:
        say("提示：不是管理员，删除会失败。请用管理员身份运行。")
    say(f"共 {len(results)} 个设备节点，成功 {sum(1 for r in results if r['ok'])} 个。")
    return 0 if all(r["ok"] for r in results) else 2


def run_driver_install(result_path=None, bind=True, log=None):
    """安装 SDP 设备用的 WinUSB 驱动包（证书 + pnputil），需要管理员。"""
    import driver_install
    return driver_install.install(resource_path("driver"), result_path, bind=bind, log=log)


def stale_devnodes():
    """返回 Windows 里显示名还停留在 SP Blank 的设备节点。"""
    try:
        import devclean
        return [d for d in devclean.list_devnodes()
                if "SP BLANK" in (d.get("friendly") or "").upper()]
    except Exception:  # noqa: BLE001
        return []


def detect(backend):
    """返回 (kind, 产品名, 说明, 该设备绑定的驱动服务名)。"""
    from winusb_info import enumerate_usb

    devs = enumerate_usb()
    sdp = next((d for d in devs if SDP_VID_PID in d.instance.upper()), None)
    oem = next((d for d in devs if OEM_VID_PID in d.instance.upper()), None)

    if sdp is not None:
        service = sdp.service
        if service.lower() not in ("winusb", "libusbk"):
            return (S_SDP_HID, None,
                    f"SDP 模式，但驱动是 {service or '未知'} · 点「安装 USB 驱动」即可（需一次 UAC）",
                    service)
        dev = find_sdp(backend)
        if dev is None:
            return S_SDP_BAD, None, "SDP 模式，但 libusb 打不开设备", service
        try:
            product = dev.product or ""
        except Exception:  # noqa: BLE001
            product = ""
        if "FR Blank" in product:
            return S_SDP_FR, product, "SDP 模式 · 已熔断（field return）", service
        if "SP Blank" in product:
            return S_SDP_SP, product, "SDP 模式 · 未熔断", service
        return S_SDP_BAD, product, f"SDP 模式，产品名异常：{product!r}", service

    if oem is not None:
        return (S_OEM, "Stadia Controller",
                "正常模式 · 按住菜单键插线可进 SDP 模式", oem.service)
    return S_NONE, None, "未检测到手柄 · 插上 USB 线，或按住菜单键插线进 SDP", ""


class BurnWorker(threading.Thread):
    def __init__(self, backend, log, done):
        super().__init__(daemon=True)
        self.backend = backend
        self.log = log
        self.done = done

    def run(self):
        import usb.core
        import usb.util

        payload = payload_data.PERMANENT
        digest = hashlib.sha256(payload).hexdigest()
        if digest != payload_data.SHA256_PERMANENT:
            self.done(False, f"载荷校验失败\n期望 {payload_data.SHA256_PERMANENT[:16]}…\n实得 {digest[:16]}…")
            return
        self.log(f"载荷 {len(payload)} 字节，SHA256 校验通过（{digest[:16]}…）")

        dev = find_sdp(self.backend)
        if dev is None:
            self.done(False, "找不到 1fc9:0135，请重新进 SDP 模式。")
            return

        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass
        try:
            usb.util.claim_interface(dev, 0)
        except usb.core.USBError as exc:
            self.log(f"claim_interface 警告：{exc}")

        self.log("发送载荷（SET_REPORT 控制传输，wValue=0x02FF）…")
        try:
            sent = dev.ctrl_transfer(0x21, 0x09, 0x02FF, 0, payload, timeout=10000)
            self.log(f"控制传输返回 {sent} 字节")
        except usb.core.USBError as exc:
            self.log(f"传输中断：{exc}（载荷执行后芯片自行复位，通常正常）")

        self.log("等待设备以 FR Blank 身份重新枚举…")
        deadline = time.time() + BURN_TIMEOUT
        while time.time() < deadline:
            time.sleep(0.5)
            dev2 = find_sdp(self.backend)
            if dev2 is None:
                continue
            try:
                product = dev2.product or ""
            except Exception:  # noqa: BLE001
                continue
            if "FR Blank" in product:
                self.log(f"product = {product!r}")
                self.done(True, "熔断成功。\n\n手柄已进入 field return 状态，"
                                "原厂固件仍可正常启动。")
                return
            self.log(f"    …当前 product = {product!r}")

        self.done(False, "未确认成功：15 秒内没看到 FR Blank 产品名。\n"
                         "请拔线、长按 Stadia 键关机后重新进 SDP 再试。")


class App(tk.Tk):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        self.state = S_NONE
        self.product = None
        self.log_queue = queue.Queue()
        self.burning = False
        self.stale = []
        self._stale_at = 0.0

        self.title(APP_TITLE)
        self.minsize(760, 620)
        self.configure(bg="#f7f7f8")
        self._build_ui()
        self.after(200, self._drain_log)
        self.after(300, self.refresh)
        self.after(2500, self._auto_refresh)

    # ---------- UI ----------
    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        base = ("Microsoft YaHei UI", 10)
        self.option_add("*Font", base)
        style.configure("Big.TLabel", font=("Microsoft YaHei UI", 16, "bold"))
        style.configure("Sub.TLabel", foreground="#555")
        style.configure("Go.TButton", font=("Microsoft YaHei UI", 11, "bold"), padding=8)

        root = ttk.Frame(self, padding=14)
        root.pack(fill="both", expand=True)

        head = ttk.Frame(root)
        head.pack(fill="x")
        self.state_label = ttk.Label(head, text="正在检测…", style="Big.TLabel")
        self.state_label.pack(anchor="w")
        self.detail_label = ttk.Label(head, text="", style="Sub.TLabel")
        self.detail_label.pack(anchor="w", pady=(2, 0))

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, pady=12)

        steps = ttk.Frame(notebook, padding=10)
        notebook.add(steps, text=" 操作步骤 ")
        self.steps_text = tk.Text(steps, wrap="word", relief="flat", bg="#ffffff",
                                  padx=12, pady=10, height=18,
                                  font=("Microsoft YaHei UI", 10))
        steps_scroll = ttk.Scrollbar(steps, command=self.steps_text.yview)
        self.steps_text.configure(yscrollcommand=steps_scroll.set)
        self.steps_text.pack(side="left", fill="both", expand=True)
        steps_scroll.pack(side="right", fill="y")
        self._fill_steps()

        logframe = ttk.Frame(notebook, padding=10)
        notebook.add(logframe, text=" 运行日志 ")
        self.log_text = tk.Text(logframe, wrap="word", relief="flat", bg="#101014",
                                fg="#d8d8d8", insertbackground="#d8d8d8",
                                padx=10, pady=8, font=("Consolas", 9))
        log_scroll = ttk.Scrollbar(logframe, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set, state="disabled")
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        bar = ttk.Frame(root)
        bar.pack(fill="x")
        ttk.Button(bar, text="刷新检测", command=self.refresh).pack(side="left")
        self.clean_btn = ttk.Button(bar, text="清理名称缓存", command=self.on_clean_cache,
                                    state="disabled")
        self.clean_btn.pack(side="left", padx=(8, 0))
        self.drv_btn = ttk.Button(bar, text="安装 USB 驱动", command=self.on_install_driver,
                                  state="disabled")
        self.drv_btn.pack(side="left", padx=(8, 0))
        self.burn_btn = ttk.Button(bar, text="开始熔断", style="Go.TButton",
                                   command=self.on_burn, state="disabled")
        self.burn_btn.pack(side="right")
        ttk.Button(bar, text="退出", command=self.destroy).pack(side="right", padx=(0, 8))

    def _fill_steps(self):
        t = self.steps_text
        t.tag_configure("h", font=("Microsoft YaHei UI", 12, "bold"), spacing1=6, spacing3=4)
        t.tag_configure("warn", foreground="#b00020", font=("Microsoft YaHei UI", 10, "bold"))
        t.tag_configure("body", spacing3=2)

        def add(text, tag="body"):
            t.insert("end", text, tag)

        add("怎么让手柄进入 SDP 下载模式\n", "h")
        add("1. 拔掉 USB 线。\n")
        add("2. 按住菜单键（··· ，十字键右边那个椭圆键）不放，把 USB 线插上。\n")
        add("3. 插上之后松开菜单键。\n")
        add("4. 再把 菜单键 + 助理键（四色圆点圆键）+ A + Y 四个键同时按一下。\n")
        add("5. 上面的状态变成「SDP 模式 · 未熔断」后，点右下角「开始熔断」。\n")
        add("6. 新电脑首次使用：状态若显示「驱动是 HIDClass」，点左下角"
            "「安装 USB 驱动」（一次 UAC），装完把手柄拔插一次。\n\n")

        add("按键位置提示\n", "h")
        add("· 菜单键：十字键右侧那颗长条/椭圆键，印着三个点 ···。\n")
        add("· 助理键：圆形，中间有 Google 四色圆点。\n")
        add("· A / Y：右侧 ABXY 里的下面那颗、左边那颗。\n\n")

        add("说明\n", "h")
        add("· SDP 模式保持到断电；中途拔线重插不用重新按键组合。\n")
        add("· 序列号 91–94 开头的机器无法熔断，本工具会直接拦住。\n")
        add("· 熔断会永久烧掉 FIELD_RETURN eFuse，不可逆；"
            "但原厂签名固件照常启动，手柄功能不变。\n")
        add("· 如果状态显示「驱动是 HIDClass」，点左下角「安装 USB 驱动」即可，"
            "不需要另外找 Zadig。\n", "warn")

    # ---------- 状态 ----------
    def refresh(self):
        if self.burning:
            return
        try:
            kind, product, note, service = detect(self.backend)
        except Exception as exc:  # noqa: BLE001
            self.state = S_NONE
            self.set_status("检测失败", f"{exc}", "#b00020")
            self.burn_btn.configure(state="disabled")
            return

        self.state, self.product = kind, product
        self._refresh_stale()
        colors = {S_SDP_SP: "#c76a00", S_SDP_FR: "#0a7d33",
                  S_OEM: "#0a5acb", S_NONE: "#666", S_SDP_HID: "#b00020",
                  S_SDP_BAD: "#b00020"}
        titles = {S_SDP_SP: "SDP 模式 · 未熔断，可以熔断",
                  S_SDP_FR: "SDP 模式 · 已熔断（field return）",
                  S_OEM: "正常模式",
                  S_NONE: "未检测到手柄",
                  S_SDP_HID: "SDP 模式，但驱动不对",
                  S_SDP_BAD: "SDP 模式，设备打不开"}
        detail = note
        if product:
            detail = f"{note}    产品名：{product.strip()!r}    驱动：{service or '—'}"
        if self.stale:
            detail += "    ⚠ Windows 里还缓存着旧名（SP Blank），可点「清理名称缓存」"
        self.set_status(titles[kind], detail, colors[kind])
        self.burn_btn.configure(state="normal" if kind == S_SDP_SP else "disabled")
        self.drv_btn.configure(
            state="normal" if kind in (S_SDP_HID, S_NONE, S_OEM) else "disabled")

    def _refresh_stale(self):
        """节流刷新「旧名缓存」状态，避免每 2.5 秒扫一遍所有设备节点。"""
        now = time.time()
        if now - self._stale_at < 8:
            return
        self._stale_at = now
        previous = self.stale
        self.stale = stale_devnodes()
        self.clean_btn.configure(
            state="normal" if (self.stale and not self.burning) else "disabled")
        if self.stale and not previous:
            self.log(f"发现 {len(self.stale)} 个节点仍显示旧名："
                     + ", ".join(d["instance"] for d in self.stale))

    def set_status(self, title, detail, color):
        self.state_label.configure(text=title, foreground=color)
        self.detail_label.configure(text=detail)

    def _auto_refresh(self):
        self.refresh()
        self.after(2500, self._auto_refresh)

    # ---------- 日志 ----------
    def log(self, text):
        self.log_queue.put(text)

    def _drain_log(self):
        while True:
            try:
                text = self.log_queue.get_nowait()
            except queue.Empty:
                break
            stamp = time.strftime("%H:%M:%S")
            self.log_text.configure(state="normal")
            self.log_text.insert("end", f"[{stamp}] {text}\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        self.after(150, self._drain_log)

    # ---------- 熔断 ----------
    def on_burn(self):
        if self.burning:
            return
        if self.state == S_SDP_FR:
            messagebox.showinfo(APP_TITLE, "这颗手柄已经熔断过了，不需要重复操作。")
            return
        if not ConfirmDialog(self).result:
            self.log("用户取消。")
            return

        self.burning = True
        self.burn_btn.configure(state="disabled")
        self.set_status("正在熔断…", "不要拔线、不要断电", "#c76a00")
        self.log("=" * 46)
        self.log("开始熔断")

        worker = BurnWorker(self.backend, self.log, self._burn_done)
        worker.start()

    def _burn_done(self, ok, message):
        self.burning = False
        self.log(("成功：" if ok else "失败：") + message.replace("\n", " "))
        self._stale_at = 0
        self.refresh()
        if not ok:
            messagebox.showerror(APP_TITLE, message)
            return
        messagebox.showinfo(APP_TITLE, message)
        if self.stale:
            if messagebox.askyesno(
                    APP_TITLE,
                    "熔断完成。\n\nWindows 里还缓存着旧名字（SP Blank RT Family），"
                    "设备管理器/托盘会一直显示旧名。\n\n现在清掉吗？（需要一次管理员确认）"):
                self.on_clean_cache()

    # ---------- 清理名称缓存 ----------
    def on_clean_cache(self):
        if self.burning:
            return
        if not is_admin():
            result = Path(tempfile.gettempdir()) / "stadia_clean_result.json"
            try:
                result.unlink()
            except OSError:
                pass
            if not relaunch_elevated(["--clean-cache", "--result", str(result)]):
                messagebox.showwarning(APP_TITLE, "提权被取消，未做任何改动。")
                self.log("提权被取消。")
                return
            self.log("已请求管理员权限（UAC），等待清理结果 …")
            self.after(300, lambda: self._poll_clean_result(result, 0))
            return

        self.clean_btn.configure(state="disabled")
        self.log("清理设备名缓存（当前已是管理员）…")
        rc = run_cleanup(log=self.log)
        self._stale_at = 0
        self.refresh()
        if rc == 0:
            messagebox.showinfo(APP_TITLE, "清理完成。设备若仍插着会自动重装，"
                                           "否则重插一次即可看到新名字。")
        else:
            messagebox.showwarning(APP_TITLE, "有设备节点没删掉，详情见日志。")

    def _poll_clean_result(self, result, tries):
        if result.exists():
            try:
                data = json.loads(result.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                self.log(f"读取清理结果失败：{exc}")
                return
            results = data.get("results", [])
            for item in results:
                self.log(f"  {'OK  ' if item.get('ok') else 'FAIL'} {item.get('instance')}  "
                         f"{item.get('msg')}")
            ok_count = sum(1 for i in results if i.get("ok"))
            self.log(f"清理完成：{ok_count}/{len(results)} 个节点已删除")
            self._stale_at = 0
            self.refresh()
            if results and ok_count == len(results):
                messagebox.showinfo(APP_TITLE, f"已清理 {ok_count} 个设备节点。\n"
                                               "设备若仍插着会自动重装，否则重插一次即可。")
            elif results:
                messagebox.showwarning(APP_TITLE, "部分设备节点没删掉，详情见日志。")
            else:
                messagebox.showinfo(APP_TITLE, "没有找到需要清理的设备节点。")
            return
        if tries > 200:  # ~60 秒
            self.log("等待提权清理超时（可能 UAC 没点或被拒绝）")
            messagebox.showwarning(APP_TITLE, "等待提权清理超时。若刚才点了取消，可重试。")
            return
        self.after(300, lambda: self._poll_clean_result(result, tries + 1))


    # ---------- 安装驱动 ----------
    def on_install_driver(self):
        if self.burning:
            return
        if not is_admin():
            result = Path(tempfile.gettempdir()) / "stadia_driver_result.json"
            try:
                result.unlink()
            except OSError:
                pass
            if not relaunch_elevated(["--install-driver", "--result", str(result)]):
                messagebox.showwarning(APP_TITLE, "提权被取消，未安装驱动。")
                self.log("提权被取消。")
                return
            self.log("已请求管理员权限安装驱动，等待结果 …")
            self.after(300, lambda: self._poll_driver_result(result, 0))
            return

        self.drv_btn.configure(state="disabled")
        self.log("安装 WinUSB 驱动（当前已是管理员）…")
        rc = run_driver_install(log=self.log)
        self.refresh()
        if rc == 0:
            messagebox.showinfo(APP_TITLE, "驱动安装完成。\n\n请拔掉手柄、重新插一次"
                                           "（必要时重新进 SDP 模式），状态就会变成可熔断。")
        else:
            messagebox.showwarning(APP_TITLE, "驱动安装有步骤失败，详情见日志。")

    def _poll_driver_result(self, result, tries):
        if result.exists():
            try:
                data = json.loads(result.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                self.log(f"读取驱动安装结果失败：{exc}")
                return
            for step in data.get("steps", []):
                self.log(f"  {'OK  ' if step.get('ok') else 'FAIL'} {step.get('step')}  rc={step.get('rc')}")
            self.log("驱动安装" + ("完成" if data.get("ok") else "失败"))
            self.refresh()
            if data.get("ok"):
                messagebox.showinfo(APP_TITLE, "驱动安装完成。\n\n请拔掉手柄、重新插一次"
                                               "（必要时重新进 SDP 模式）。")
            else:
                messagebox.showwarning(APP_TITLE, "驱动安装失败，详情见日志。")
            return
        if tries > 200:
            self.log("等待提权安装驱动超时")
            messagebox.showwarning(APP_TITLE, "等待提权安装驱动超时，可重试。")
            return
        self.after(300, lambda: self._poll_driver_result(result, tries + 1))


class ConfirmDialog(tk.Toplevel):
    """要求手输 REOPEN 的确认框，避免误点。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.result = False
        self.title("确认熔断")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        body = ttk.Frame(self, padding=18)
        body.pack(fill="both", expand=True)

        ttk.Label(body, text="这会永久烧掉 FIELD_RETURN eFuse",
                  font=("Microsoft YaHei UI", 13, "bold"), foreground="#b00020").pack(anchor="w")
        ttk.Label(body, text=(
            "熔断不可逆，无法恢复。熔断后手柄仍会用原厂签名固件启动，"
            "功能不变；只是芯片不再拒绝未签名镜像。\n\n"
            "确认请在下框输入 REOPEN（大写）："), justify="left").pack(anchor="w", pady=(8, 10))

        self.entry = ttk.Entry(body, width=28, font=("Consolas", 12))
        self.entry.pack(anchor="w")
        self.entry.focus_set()

        self.hint = ttk.Label(body, text="", foreground="#b00020")
        self.hint.pack(anchor="w", pady=(4, 0))

        bar = ttk.Frame(body)
        bar.pack(fill="x", pady=(14, 0))
        ttk.Button(bar, text="取消", command=self._cancel).pack(side="right")
        self.ok = ttk.Button(bar, text="熔断", command=self._ok)
        self.ok.pack(side="right", padx=(0, 8))

        self.entry.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.wait_window(self)

    def _ok(self):
        if self.entry.get().strip() != "REOPEN":
            self.hint.configure(text="输入不匹配，必须是 REOPEN")
            return
        self.result = True
        self.destroy()

    def _cancel(self):
        self.result = False
        self.destroy()


def enable_dpi():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


_CLI_LINES = []


def emit(msg=""):
    """命令行模式下同时打印并留档（窗口版 exe 没有 stdout）。"""
    print(msg)
    _CLI_LINES.append(str(msg))


def flush_cli_log():
    if not _CLI_LINES:
        return
    try:
        import tempfile
        (Path(tempfile.gettempdir()) / "stadia_burn_cli.txt").write_text(
            "\n".join(_CLI_LINES), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def cli(backend):
    parser = argparse.ArgumentParser(description="Stadia 手柄熔断工具")
    parser.add_argument("--check", action="store_true", help="只打印设备状态")
    parser.add_argument("--burn", action="store_true", help="命令行直接熔断")
    parser.add_argument("--yes", action="store_true", help="跳过确认")
    parser.add_argument("--force", action="store_true", help="已熔断也照发载荷（用于自测）")
    args = parser.parse_args()

    if args.check:
        kind, product, note, service = detect(backend)
        lines = [f"state={kind} product={product!r} service={service!r}", note]
        text = "\n".join(lines)
        emit(text)
        return 0

    if args.burn:
        kind, product, note, service = detect(backend)
        emit(f"当前状态：{kind} / {note}")
        if kind == S_SDP_FR and not args.force:
            emit("已经熔断过，退出。")
            return 1
        if kind != S_SDP_SP and not (args.force and kind == S_SDP_FR):
            emit("设备不在 SDP 模式（或驱动不对），退出。")
            return 1
        if not args.yes:
            emit("需要 --yes 才执行。")
            return 1
        payload = payload_data.PERMANENT
        digest = hashlib.sha256(payload).hexdigest()
        emit(f"载荷 SHA256 = {digest}")
        if digest != payload_data.SHA256_PERMANENT:
            emit("载荷校验失败，退出。")
            return 3

        import usb.core
        import usb.util
        dev = find_sdp(backend)
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass
        try:
            usb.util.claim_interface(dev, 0)
        except usb.core.USBError:
            pass
        emit(f"载荷 {len(payload)} 字节，发送 …")
        try:
            sent = dev.ctrl_transfer(0x21, 0x09, 0x02FF, 0, payload, timeout=10000)
            emit(f"控制传输返回 {sent} 字节")
        except usb.core.USBError as exc:
            emit(f"传输中断：{exc}")
        deadline = time.time() + BURN_TIMEOUT
        while time.time() < deadline:
            time.sleep(0.5)
            dev2 = find_sdp(backend)
            if dev2 is None:
                continue
            try:
                prod = dev2.product or ""
            except Exception:  # noqa: BLE001
                continue
            if "FR Blank" in prod:
                emit(f"成功：product = {prod!r}")
                return 0
        emit("未确认成功")
        return 2

    app = App(backend)
    app.mainloop()
    return 0


if __name__ == "__main__":
    try:
        enable_dpi()
        # --clean-cache / --install-driver 是提权后的自调用入口，不需要 libusb
        if "--clean-cache" in sys.argv or "--install-driver" in sys.argv:
            def _arg(name, default=None):
                if name in sys.argv:
                    idx = sys.argv.index(name)
                    if idx + 1 < len(sys.argv):
                        return sys.argv[idx + 1]
                return default

            result_path = _arg("--result")
            if "--install-driver" in sys.argv:
                code = run_driver_install(result_path, bind="--no-bind" not in sys.argv,
                                          log=emit)
            else:
                code = run_cleanup(result_path, match=_arg("--match", "VID_1FC9&PID_0135"))
        else:
            backend = load_backend()
            code = cli(backend)
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        import tempfile
        import traceback
        code = 1
        tb = traceback.format_exc()
        try:
            (Path(tempfile.gettempdir()) / "stadia_burn_crash.txt").write_text(
                tb, encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        try:
            messagebox.showerror(APP_TITLE, tb[-1800:])
        except Exception:  # noqa: BLE001
            pass
    finally:
        if "code" in locals():
            flush_cli_log()
    sys.exit(code)
