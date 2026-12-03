"""卸载（清理）Stadia / NXP 设备在 Windows 里的 devnode，用于刷新缓存的设备名。

为什么需要：FriendlyName 是设备首次安装时写进注册表的，熔断后芯片改名成
FR Blank RT Family，Windows 仍显示 SP Blank RT Family。把 devnode 删掉，
下次枚举/重插时 Windows 会按总线报告的名字重建。

为什么用 SetupAPI 而不是 pnputil：可以直接拿到结果、能处理非在位的幽灵设备，
而且不需要解析命令行输出。
"""
import ctypes
import ctypes.wintypes as wt

from winusb_info import GUID, SP_DEVINFO_DATA, setupapi

DIGCF_PRESENT = 0x02
DIGCF_ALLCLASSES = 0x04

SPDRP_FRIENDLYNAME = 0x0C
SPDRP_DEVICEDESC = 0x00

DIF_REMOVE = 0x00000005
DI_REMOVEDEVICE_GLOBAL = 0x00000001

ERROR_NO_SUCH_DEVINST = 0x00000493
ERROR_SUCCESS_REBOOT_REQUIRED = 0x0000064A

setupapi.SetupDiGetClassDevsW.restype = wt.HANDLE
setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
setupapi.SetupDiCallClassInstaller.argtypes = [wt.DWORD, wt.HANDLE, ctypes.POINTER(SP_DEVINFO_DATA)]
setupapi.SetupDiCallClassInstaller.restype = wt.BOOL
setupapi.SetupDiSetClassInstallParamsW.argtypes = [
    wt.HANDLE, ctypes.POINTER(SP_DEVINFO_DATA), ctypes.c_void_p, wt.DWORD]
setupapi.SetupDiSetClassInstallParamsW.restype = wt.BOOL
setupapi.SetupDiGetDeviceRegistryPropertyW.argtypes = [
    wt.HANDLE, ctypes.POINTER(SP_DEVINFO_DATA), wt.DWORD,
    ctypes.POINTER(wt.DWORD), ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD),
]
setupapi.SetupDiGetDeviceRegistryPropertyW.restype = wt.BOOL


class SP_CLASSINSTALL_HEADER(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("InstallFunction", wt.DWORD)]


class SP_REMOVEDEVICE_PARAMS(ctypes.Structure):
    _fields_ = [
        ("ClassInstallHeader", SP_CLASSINSTALL_HEADER),
        ("Scope", wt.DWORD),
        ("HwProfile", wt.DWORD),
    ]


def _string_prop(hdev, devinfo, prop):
    buf = ctypes.create_string_buffer(1024)
    needed = wt.DWORD(0)
    ok = setupapi.SetupDiGetDeviceRegistryPropertyW(
        hdev, ctypes.byref(devinfo), prop, None, buf, len(buf), ctypes.byref(needed))
    if not ok:
        return ""
    return buf.raw[:needed.value].decode("utf-16-le", "replace").rstrip("\x00")


def _enum(enumerator, flags):
    hdev = setupapi.SetupDiGetClassDevsW(None, enumerator, None, flags)
    if hdev == wt.HANDLE(-1).value or not hdev:
        return
    try:
        index = 0
        while True:
            devinfo = SP_DEVINFO_DATA()
            devinfo.cbSize = ctypes.sizeof(SP_DEVINFO_DATA)
            if not setupapi.SetupDiEnumDeviceInfo(hdev, index, ctypes.byref(devinfo)):
                break
            index += 1
            buf = ctypes.create_unicode_buffer(512)
            needed = wt.DWORD(0)
            if not setupapi.SetupDiGetDeviceInstanceIdW(
                    hdev, ctypes.byref(devinfo), buf, len(buf), ctypes.byref(needed)):
                continue
            yield hdev, devinfo, buf.value
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)


def list_devnodes(match="VID_1FC9&PID_0135"):
    """列出匹配的设备节点（含非在位的幽灵设备），带显示名。"""
    found = {}
    for enumerator in ("USB", "HID"):
        for present, flags in ((True, DIGCF_PRESENT), (False, DIGCF_ALLCLASSES)):
            for hdev, devinfo, instance in _enum(enumerator, flags):
                if match.upper() not in instance.upper():
                    continue
                item = found.setdefault(instance, {
                    "instance": instance,
                    "present": False,
                    "friendly": "",
                    "desc": "",
                })
                item["present"] = item["present"] or present
                if not item["friendly"]:
                    item["friendly"] = _string_prop(hdev, devinfo, SPDRP_FRIENDLYNAME)
                    item["desc"] = _string_prop(hdev, devinfo, SPDRP_DEVICEDESC)
    return sorted(found.values(), key=lambda d: d["instance"])


def remove_devnode(instance):
    """按实例 ID 删除一个 devnode。返回 (ok, 说明)。"""
    for enumerator in ("USB", "HID"):
        for _hdev, devinfo, inst in _enum(enumerator, DIGCF_ALLCLASSES):
            if inst.upper() != instance.upper():
                continue
            hdev = _hdev
            params = SP_REMOVEDEVICE_PARAMS()
            params.ClassInstallHeader.cbSize = ctypes.sizeof(SP_CLASSINSTALL_HEADER)
            params.ClassInstallHeader.InstallFunction = DIF_REMOVE
            params.Scope = DI_REMOVEDEVICE_GLOBAL
            params.HwProfile = 0
            if not setupapi.SetupDiSetClassInstallParamsW(
                    hdev, ctypes.byref(devinfo), ctypes.byref(params), ctypes.sizeof(params)):
                return False, f"SetClassInstallParams 失败（WinError {ctypes.get_last_error()}）"
            if not setupapi.SetupDiCallClassInstaller(DIF_REMOVE, hdev, ctypes.byref(devinfo)):
                err = ctypes.get_last_error()
                if err == ERROR_NO_SUCH_DEVINST:
                    return True, "设备已不在"
                if err == ERROR_SUCCESS_REBOOT_REQUIRED:
                    return True, "已删除，需重启生效"
                if not err:
                    return False, "DIF_REMOVE 失败（多半是权限不足，需要管理员）"
                return False, f"DIF_REMOVE 失败（WinError {err}）"
            return True, "已删除"
    return False, "没找到该实例"
