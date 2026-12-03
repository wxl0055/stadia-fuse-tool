"""无第三方依赖的 USB 设备枚举（SetupAPI），用来判断手柄当前状态和绑定的驱动。

pyusb/libusb 在 Windows 上只能看到绑了 WinUSB / libusbK 的设备，看不到
HID 驱动的设备，所以"手柄在不在、绑的是什么驱动"必须另走 SetupAPI。
"""
import ctypes
import ctypes.wintypes as wt

DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10

SPDRP_DEVICEDESC = 0x00
SPDRP_HARDWAREID = 0x01
SPDRP_SERVICE = 0x04

MAX_PATH = 260


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("ClassGuid", GUID),
        ("DevInst", wt.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


def _guid(d1, d2, d3, tail):
    return GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*tail))


# {A5DCBF10-6530-11D2-901F-00C04FB951ED} = GUID_DEVINTERFACE_USB_DEVICE
USB_DEVICE_GUID = _guid(0xA5DCBF10, 0x6530, 0x11D2,
                        (0x90, 0x1F, 0x00, 0xC0, 0x4F, 0xB9, 0x51, 0xED))

setupapi = ctypes.WinDLL("setupapi.dll")
setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
setupapi.SetupDiGetClassDevsW.restype = wt.HANDLE
setupapi.SetupDiEnumDeviceInfo.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(SP_DEVINFO_DATA)]
setupapi.SetupDiEnumDeviceInfo.restype = wt.BOOL
setupapi.SetupDiGetDeviceRegistryPropertyW.argtypes = [
    wt.HANDLE, ctypes.POINTER(SP_DEVINFO_DATA), wt.DWORD,
    ctypes.POINTER(wt.DWORD), ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD),
]
setupapi.SetupDiGetDeviceRegistryPropertyW.restype = wt.BOOL
setupapi.SetupDiGetDeviceInstanceIdW.argtypes = [
    wt.HANDLE, ctypes.POINTER(SP_DEVINFO_DATA),
    wt.LPWSTR, wt.DWORD, ctypes.POINTER(wt.DWORD),
]
setupapi.SetupDiGetDeviceInstanceIdW.restype = wt.BOOL
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [wt.HANDLE]
setupapi.SetupDiDestroyDeviceInfoList.restype = wt.BOOL


def _prop(hdev, devinfo, prop):
    buf = ctypes.create_string_buffer(2048)
    needed = wt.DWORD(0)
    ok = setupapi.SetupDiGetDeviceRegistryPropertyW(
        hdev, ctypes.byref(devinfo), prop, None, buf, len(buf), ctypes.byref(needed))
    if not ok:
        return None
    raw = buf.raw[:needed.value]
    if prop == SPDRP_HARDWAREID:
        return [s for s in raw.decode("utf-16-le", "replace").split("\x00") if s]
    return raw.decode("utf-16-le", "replace").rstrip("\x00")


class UsbDevice:
    def __init__(self, instance, desc, service, hardware_ids):
        self.instance = instance
        self.desc = desc
        self.service = service
        self.hardware_ids = hardware_ids

    @property
    def vid_pid(self):
        for part in self.instance.split("\\"):
            if part.upper().startswith("VID_"):
                return part.upper()
        return ""

    def __repr__(self):
        return f"<{self.vid_pid} {self.desc!r} svc={self.service} {self.instance}>"


def enumerate_usb():
    """返回当前在位的 USB 设备列表（只看 devnode 实例，不需要驱动信息外的权限）。"""
    hdev = setupapi.SetupDiGetClassDevsW(
        ctypes.byref(USB_DEVICE_GUID), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if hdev == wt.HANDLE(-1).value or not hdev:
        return []
    out = []
    seen = set()
    try:
        index = 0
        while True:
            devinfo = SP_DEVINFO_DATA()
            devinfo.cbSize = ctypes.sizeof(SP_DEVINFO_DATA)
            if not setupapi.SetupDiEnumDeviceInfo(hdev, index, ctypes.byref(devinfo)):
                break
            index += 1

            buf = ctypes.create_unicode_buffer(MAX_PATH * 2)
            needed = wt.DWORD(0)
            if not setupapi.SetupDiGetDeviceInstanceIdW(
                    hdev, ctypes.byref(devinfo), buf, len(buf), ctypes.byref(needed)):
                continue
            if buf.value in seen:
                continue
            seen.add(buf.value)

            out.append(UsbDevice(
                instance=buf.value,
                desc=_prop(hdev, devinfo, SPDRP_DEVICEDESC) or "",
                service=_prop(hdev, devinfo, SPDRP_SERVICE) or "",
                hardware_ids=_prop(hdev, devinfo, SPDRP_HARDWAREID) or [],
            ))
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)
    return out
