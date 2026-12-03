#!/usr/bin/env python3
"""Stadia 手柄 · Windows 原生 SDP 工具（WinUSB + 控制传输）

为什么不用 hidapi：这台机器上 1fc9:0135 被 Zadig/libwdi 装成了 WinUSB，
Windows 的 HID 栈管不到它；同时 ROM 的 SDP 设备只有 EP 0x81 一个中断 IN 端点，
主机侧的下发本来就是走控制传输 SET_REPORT（HID class 请求 0x09）。
这样恰好绕开 hidclass 对报告长度/报告 ID 的校验，2047 字节的漏洞利用载荷能原样送达。

用法：
  sdp_libusb.py status            看当前设备与产品名（SP/FR）
  sdp_libusb.py test              发一条无害的 WRITE_FILE 到 DTCM，验证传输（应回 0x00000000）
  sdp_libusb.py romc              只打 ROMC 补丁（可逆，断电即失效）——正式熔断前的演练
  sdp_libusb.py burn --yes        烧 FIELD_RETURN eFuse（不可逆）
"""
import argparse
import struct
import sys
import time

import usb.core
import usb.util
import libusb_package

import payload_data  # 内嵌的漏洞载荷（由 make_payload_data.py 生成）

VID, PID = 0x1FC9, 0x0135
EP_IN = 0x81
SCRATCH = 0x20000000

SDP_WRITE_FILE = 0x0404
# WRITE_FILE 的 Report4 用 0x88888888 表示"数据接收完成"（成功），不是错误码
WRITE_FILE_COMPLETE = 0x88888888
HAB_MODE = {
    0x12343412: "closed（HAB 关闭/签名校验生效）",
    0x56787856: "open or field return（HAB 已开 / 熔断态）",
}


def backend():
    return libusb_package.get_libusb1_backend()


def find():
    return usb.core.find(idVendor=VID, idProduct=PID, backend=backend())


def open_device():
    dev = find()
    if dev is None:
        sys.exit("找不到 1fc9:0135。手柄需要处于 SDP 模式（按住菜单键插线，再按 菜单+助理+A+Y）")
    try:
        dev.set_configuration()
    except usb.core.USBError:
        pass  # 已经配置过，WinUSB 会报错但不影响后续
    try:
        usb.util.claim_interface(dev, 0)
    except usb.core.USBError as exc:
        print(f"[!] claim_interface: {exc}")
    return dev


def send_report(dev, data, timeout=5000):
    """HID SET_REPORT（输出报告）。data[0] 是报告 ID，与 Linux hidraw 下发的字节流一致。"""
    return dev.ctrl_transfer(0x21, 0x09, 0x200 | data[0], 0, data, timeout=timeout)


def recv_report(dev, timeout_ms=2000):
    try:
        return bytes(dev.read(EP_IN, 64, timeout=timeout_ms))
    except usb.core.USBTimeoutError:
        return None
    except usb.core.USBError:
        return None


def cmd_report(address, fmt, count):
    return struct.pack(">BHIBIIB", 1, SDP_WRITE_FILE, address, fmt, count, count, 0)


def write_file(dev, address, blob, chunk=1024):
    send_report(dev, cmd_report(address, 0, len(blob)))
    for start in range(0, len(blob), chunk):
        piece = blob[start:start + chunk].ljust(chunk, b"\x00")
        send_report(dev, b"\x02" + piece)
    hab_modes = []
    deadline = time.time() + 5
    while time.time() < deadline:
        rep = recv_report(dev, 500)
        if rep is None:
            continue
        if rep[0] == 0x03:      # HAB 模式报告
            hab_modes.append(struct.unpack(">I", rep[1:5])[0])
            continue
        if rep[0] == 0x04:      # 结果报告
            return struct.unpack(">I", rep[1:5])[0], hab_modes
    return None, hab_modes


def product_of(dev):
    try:
        return dev.product
    except Exception:  # noqa: BLE001
        return None


def action_status():
    dev = find()
    if dev is None:
        print("未发现 1fc9:0135（不在 SDP 模式）")
        return 1
    prod = product_of(dev)
    print(f"设备: {dev.idVendor:04x}:{dev.idProduct:04x}  product={prod!r}  bus={dev.bus} addr={dev.address}")
    if prod and "FR Blank" in prod:
        print("=> 已经是 field return 状态：熔丝此前已烧。")
    elif prod and "SP Blank" in prod:
        print("=> 仍是 SP Blank：熔丝未烧。")
    return 0


def action_test():
    dev = open_device()
    print(f"product={product_of(dev)!r}")
    blob = bytes(range(16))
    status, hab_modes = write_file(dev, SCRATCH, blob)
    for mode in hab_modes:
        print(f"    HAB 模式报告 0x{mode:08x} -> {HAB_MODE.get(mode, '未识别')}")
    if status is None:
        print("=> 没有收到结果报告，传输链路不通")
        return 1
    if status == WRITE_FILE_COMPLETE:
        print(f"=> 0x{status:08x} = WRITE_FILE COMPLETE（写入成功）")
        return 0
    print(f"=> 结果 0x{status:08x}（非完成码，按失败处理）")
    return 1


def action_payload(permanent):
    payload = payload_data.PERMANENT if permanent else payload_data.ROMC
    print(f"载荷 {len(payload)} 字节，首字节（报告 ID）= 0x{payload[0]:02x}")
    dev = open_device()
    prod = product_of(dev)
    print(f"当前 product={prod!r}")

    if permanent:
        if prod and "FR Blank" in prod:
            print("已经是 FR 状态，无需再烧。")
            return 0
        print("!! 这会永久烧掉 FIELD_RETURN eFuse，不可逆。")
        answer = input('输入大写 REOPEN 继续，其他任意内容取消: ').strip()
        if answer != "REOPEN":
            print("已取消。")
            return 1
    else:
        print("ROMC 模式：只打内存补丁，断电即恢复，不碰 eFuse。")

    print("发送载荷 ...")
    try:
        written = send_report(dev, payload, timeout=10000)
        print(f"控制传输返回 {written} 字节")
    except usb.core.USBError as exc:
        # 载荷执行后芯片会自行复位进 SDP，传输被中断是正常现象
        print(f"传输中断（载荷执行后复位，通常正常）: {exc}")

    if not permanent:
        time.sleep(0.5)
        dev2 = find()
        if dev2 is None:
            print("=> 设备没回来，SDP 状态可能已损坏，请断电重试")
            return 2
        print(f"=> 设备仍在，product={product_of(dev2)!r}")
        return 0

    # 永久模式：等设备以 FR Blank 身份重新枚举
    deadline = time.time() + 10
    while time.time() < deadline:
        time.sleep(0.5)
        dev2 = find()
        if dev2 is None:
            continue
        prod2 = product_of(dev2)
        if prod2 and "FR Blank" in prod2:
            print(f"=> 成功：product={prod2!r}（field return 已生效）")
            return 0
        if prod2:
            print(f"   等待中 ... product={prod2!r}")
    dev2 = find()
    print(f"=> 未确认成功，当前 product={product_of(dev2) if dev2 else None!r}")
    return 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["status", "test", "romc", "burn"])
    parser.add_argument("--yes", action="store_true", help="burn 时跳过交互确认（仍会打印警告）")
    args = parser.parse_args()

    if args.action == "status":
        return action_status()
    if args.action == "test":
        return action_test()
    if args.action == "romc":
        return action_payload(permanent=False)
    if args.action == "burn":
        if args.yes:
            print("!! 已指定 --yes，跳过输入确认，直接烧 FIELD_RETURN。")
            global input
            input = lambda *a, **k: "REOPEN"  # noqa: E731
        return action_payload(permanent=True)


if __name__ == "__main__":
    sys.exit(main())
