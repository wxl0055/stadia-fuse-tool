# Stadia 手柄熔断工具（Windows） / Stadia Controller Fuse Tool (Windows)

[中文](#zh) | [English](#en)

> **主项目 / Main project**：[wxl0055/stadia-xbox-controller-firmware](https://github.com/wxl0055/stadia-xbox-controller-firmware)
> —— 把 Stadia 手柄变成 Xbox 手柄的固件与说明。本工具是它的**前置步骤**：先熔断签名校验，才能刷入未签名固件。
>
> This tool is the **prerequisite** for the main project: burn the signature fuse first, then flash the unsigned firmware.

---

<a id="zh"></a>

## 中文

### ⚠️ 风险提示（务必先读完）

**1. 熔断不可逆。**
本工具烧写的是芯片内部的一次性 eFuse（`FIELD_RETURN`）。烧了就是烧了，没有软件/硬件手段恢复，
也不能靠刷固件撤销。它改变的是"芯片是否拒绝未签名镜像"这件事，不是某个可回滚的设置。

**2. 有把设备弄成不可用的风险。**
虽然流程是"发一条 2047 字节的 HID 报告，由芯片自己完成烧写并复位"，但中途断电、拔线、USB 异常、
在非目标芯片上运行，都可能让设备停在异常状态。作者不对任何变砖、丢数据或时间损失负责。

**3. 只适用于你自己拥有、且确认是 PVT 量产版的机器。**
序列号以 `91`–`94` 开头的设备无法熔断（工具会直接拦下）。DVT 机器、工程样品、别人的设备、
公司资产、还在保修期内的设备，都不要试。

**4. 会改动本机系统的信任库。**
"安装 USB 驱动"这一步会把一张自签证书装进 **「受信任的根证书颁发机构」** 和 **「受信任的发布者」**，
因为 SDP 设备的 WinUSB 驱动包（libwdi 生成）就是用这张证书签的。这与手动运行 Zadig 的效果相同，
但意味着你扩大了该证书的信任范围。**不接受就不要用这个按钮**，改用手动 Zadig。

**5. 没有担保。**
本程序按 GPL-3.0 "AS IS" 提供，不附带任何明示或暗示的担保。出问题不要来找作者索赔。

**6. 与 Google、NXP 无关。**
本项目非官方，未获任何授权或背书。Stadia 服务已停止，但请自行确认所在地法律与你对设备的处置权。

**一句话**：能接受"这颗手柄可能从此报废、且熔断不可撤销"，再往下看。否则关掉页面。

另请一并阅读文末的 **《工具声明》**（用途限定、禁止用途、无担保、无遥测、再分发条件）。

### 它做什么 / 不做什么

| 做 | 不做 |
|---|---|
| 烧 `FIELD_RETURN` eFuse，解除签名校验 | 不刷固件、不改按键/协议/回报率 |
| 检测手柄是否已在 SDP 模式、是否已熔断 | 不备份、不恢复、不回滚（熔断本身做不到） |
| 新机器上一键装 WinUSB 驱动 | 不碰其他 USB 设备 |
| 清理 Windows 缓存的旧设备名 | 不免除你自己对设备的责任 |

固件请用主项目：[stadia-xbox-controller-firmware](https://github.com/wxl0055/stadia-xbox-controller-firmware)。

### 运行环境

- Windows 10 / 11，**x64**
- 不需要安装 Python：从 [Releases](https://github.com/wxl0055/stadia-fuse-tool/releases/latest)
  下载 `StadiaBurn.exe`，单文件，已内置运行时、libusb 和驱动包
- 需要两次管理员确认（装驱动、清理名称缓存），熔断本身不需要管理员

### 使用（图形界面）

1. 运行 `StadiaBurn.exe`。
2. **进入 SDP 模式**（顺序不能错）：
   1. 拔掉 USB 线；
   2. 按住**菜单键**（十字键右侧、印着 `···` 的椭圆键）不放，把 USB 线插上；
   3. 插上后松开菜单键；
   4. 再把 **菜单键 + 助理键（四色圆点圆键）+ A + Y** 四个键同时按一下。
3. 状态栏应显示 **「SDP 模式 · 未熔断」**。
   - 若显示 **「SDP 模式，但驱动是 HIDClass」**：点左下角 **「安装 USB 驱动」**，过 UAC，
     然后把手柄拔插一次（必要时重新按键进 SDP）。
   - 若显示 **「正常模式」**：说明键序没做对，回到第 2 步。
4. 点右下角 **「开始熔断」**，在弹窗里输入大写 `REOPEN` 确认。
5. 烧写完成芯片会自行复位，产品名变成 **`FR Blank RT Family`**，工具会提示成功。
6. 熔断后工具会问要不要顺手清掉 Windows 里缓存的旧设备名（让设备管理器别再显示 `SP Blank`）。

### 使用（命令行）

```powershell
StadiaBurn.exe --check                          # 只看状态（结果同时写 %TEMP%\stadia_burn_cli.txt）
StadiaBurn.exe --install-driver                 # 装 WinUSB 驱动（需管理员）
StadiaBurn.exe --burn --yes                     # 直接熔断，不弹确认
StadiaBurn.exe --clean-cache                    # 清理名称缓存（需管理员）
StadiaBurn.exe --clean-cache --match "HID\VID_1FC9"   # 只清匹配子串的节点
```

`--burn` 之外都只读或只改驱动/注册表，不碰 eFuse。

### 验证

| 检查 | 未熔断 | 已熔断 |
|---|---|---|
| USB 产品名（实时读字符串描述符） | `SP Blank RT Family` | `FR Blank RT Family` |
| SDP HAB 模式报告（report 0x03） | `0x12343412`（closed） | `0x56787856`（open / field return） |

注意：Windows 设备管理器里的名字是**首次安装时缓存的**，熔断后可能仍显示 `SP Blank`，
以工具读到的实时产品名为准；可用「清理名称缓存」让它同步。

### 它到底怎么工作

1. SDP 设备的 ROM 固件把 HID 输出报告写进 `sdp_hid_request` 缓冲区时，**写到了 +3 偏移**，
   最多溢出 3 字节，正好覆盖相邻的 `sdp_dev` 结构里的 `usb_device` 指针低 3 字节。
2. 利用载荷把该指针指向报告缓冲区内的伪造 `usb_device` / EHCI 状态结构，让 ROM 在下一轮
   事务完成中断里调用我们的 shellcode。
3. shellcode 按 OCOTP 时序烧写 `FIELD_RETURN`（eFuse 0 的 bit 31），然后调 `runBootloader()`
   复位回 SDP。复位后 ROM 读到熔丝已置位，产品名变成 `FR Blank RT Family`。
4. Windows 上原本卡住的是 hidclass：它会拦下 2047 字节、报告 ID 未声明的输出报告。
   本工具改用 **WinUSB + pyusb 直接发 `SET_REPORT` 控制传输**（`0x21/0x09`，`wValue=0x02FF`，
   报告 ID 作为数据首字节），与上游在 Linux 上通过 hidapi 发出的字节流完全一致。

### 已知限制

- **驱动依赖**：SDP 设备必须是 WinUSB。全新系统上是 HIDClass，需要工具里的「安装 USB 驱动」或手动 Zadig。
- **一次会话一条命令**：成功 `WRITE_FILE` 之后，同一 SDP 会话里再发命令可能超时（数据阶段后没清 IN 报告）。
  不影响熔断；断电重进 SDP 即可。
- **exe 未签名**：首次运行可能被 SmartScreen 或杀软拦（PyInstaller 单文件常见误报），自行判断是否放行。
- **只在 x64 上验证过**；ARM64 未测，32 位 Windows 不支持。

### 构建

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyusb libusb-package pyinstaller
powershell -ExecutionPolicy Bypass -File .\build.ps1 -Python .\.venv\Scripts\python.exe
```

产物在 `release\StadiaBurn.exe`。载荷已内嵌（`src/payload_data.py`，运行时校验 SHA256），
重新生成见 `src/make_payload_data.py`。

### 相关项目

| 项目 | 说明 |
|---|---|
| [stadia-xbox-controller-firmware](https://github.com/wxl0055/stadia-xbox-controller-firmware) | **主项目**：Xbox 固件与版本说明 |
| [stadia-xbox-flasher](https://github.com/wxl0055/stadia-xbox-flasher) | Windows 刷机工具 |
| [TommyLiu06/Stadia-Xbox-Firmware](https://github.com/TommyLiu06/Stadia-Xbox-Firmware) | 上游：`.bin` 固件与 `nxp-sdp-overrun` 漏洞利用 |

用法顺序：**先用本工具熔断 → 再用刷机工具写入主项目固件**。

### 第三方组件与许可

| 组件 | 许可 | 说明 |
|---|---|---|
| 本仓库代码 | GPL-3.0 | 见 `LICENSE` |
| nxp-sdp-overrun（载荷与原理） | GPL-3.0 | © Thomas Hebb；载荷由其 `main.py` 生成 |
| libwdi 生成的 INF/CAT（`driver/`） | LGPL-3.0 | © Pete Batard；驱动本体为 Windows 自带 `winusb.sys` |
| libusb-1.0（`libusb-1.0.dll`） | LGPL-2.1 | 原样打包，未修改 |
| Python / Tcl/Tk（打包进 exe） | PSF / BSD 类 | 由 PyInstaller 打包 |

详见 `NOTICE.md`。再分发时请一并满足上述许可（尤其 GPL/LGPL 的源码提供义务）。

### 工具声明

本节是本工具的正式声明，与上面的风险提示具有同等效力。

**1. 用途限定。**
本工具仅用于个人学习、安全研究，以及处置**你本人拥有**的 Google Stadia 手柄。
它修改的是你自己设备的芯片配置，不涉及任何网络服务、账号或他人数据。

**2. 禁止用途。**
不得用于商业翻新、批量改写他人或第三方设备、规避他人设备的安全控制，
或任何违反所在地法律法规的用途。把本工具用于你无权处置的设备，后果由使用者自负。

**3. 非官方、无背书。**
本项目为个人作品，与 Google、NXP、libwdi/Zadig 的作者均无隶属、合作或授权关系。
"Stadia"、"Google"、"NXP"、"i.MX" 等名称与商标归各自权利人所有，此处仅作说明性使用。

**4. 无担保与责任限制。**
本程序按 GPL-3.0 以 "AS IS" 提供，不附带任何明示或暗示的担保，包括但不限于适销性、
特定用途适用性与不侵权。作者不对任何直接或间接损失负责——设备损坏、数据丢失、
保修失效、业务中断或法律纠纷，一概不由作者承担。

**5. 不可逆性。**
熔断写入的是一次性 eFuse，**没有撤销手段**。运行前请确认你能接受这颗手柄
"签名校验被永久解除"这一事实。工具会在真正烧写前要求你手输 `REOPEN` 确认。

**6. 不联网、无遥测。**
工具不发起任何网络请求，不上传设备信息、序列号或使用数据；只在本地读写
USB 设备、驱动库、设备名称缓存，以及 `%TEMP%` 下的日志。

**7. 再分发。**
允许在 GPL-3.0 条款下再分发。再分发时请保留 `LICENSE`、`NOTICE.md` 与本节声明，
并自行承担由分发行为产生的全部责任。

**8. 视为接受。**
下载、构建或运行本工具，即视为你已阅读并接受上述全部条款。若不同意，请立即停止使用并删除本工具。

### 免责声明

本项目仅供学习与处置**你自己拥有**的设备。作者不对任何直接或间接损失负责，包括但不限于设备损坏、
数据丢失、保修失效、违反当地法律或服务条款。**使用即表示你已理解并接受上述全部风险。**

---

<a id="en"></a>

## English

### ⚠️ Risk notice (read this first)

**1. The fuse burn is irreversible.**
This tool burns a one-time eFuse inside the chip (`FIELD_RETURN`). Once burned, it cannot be undone by
software, hardware, or reflashing. It changes whether the chip rejects unsigned images; it is not a
reversible setting.

**2. It can leave your device unusable.**
The flow is "send one 2047-byte HID report and let the chip burn the fuse and reset itself", but power
loss, unplugging, USB glitches, or running it on a non-target chip mid-way can leave the device in a bad
state. The author is not responsible for bricked devices, lost data, or lost time.

**3. Only for devices you own, and only PVT units.**
Serial numbers starting with `91`–`94` cannot be fused (the tool refuses them). Do not try DVT units,
engineering samples, someone else's controller, company property, or anything still under warranty.

**4. It modifies your system trust store.**
The "install USB driver" step imports a self-signed certificate into **Trusted Root Certification
Authorities** and **Trusted Publishers**, because the WinUSB driver package for the SDP device (generated
by libwdi) is signed with it. This is exactly what running Zadig does manually, but it does widen that
certificate's trust scope. **If you are not comfortable with that, do not use the button** — use Zadig
manually instead.

**5. No warranty.**
Provided under GPL-3.0 "AS IS", without any express or implied warranty. Do not ask the author for
compensation if something breaks.

**6. Not affiliated with Google or NXP.**
Unofficial project, without authorization or endorsement. Stadia is discontinued, but you are responsible
for confirming the laws in your jurisdiction and your right to modify your device.

**Bottom line:** continue only if you accept that this controller may be permanently damaged and that the
burn cannot be undone. Otherwise close this page.

Also read the **Tool Statement** at the end (usage limits, prohibited uses, warranty, telemetry,
redistribution).

### What it does / does not do

| Does | Does not |
|---|---|
| Burns the `FIELD_RETURN` eFuse to lift signature checks | Flash firmware, or change buttons/protocols/polling rate |
| Detects SDP mode and whether the unit is already fused | Back up, restore, or roll back (impossible for a fuse) |
| Installs the WinUSB driver on a clean machine | Touch any other USB device |
| Cleans the stale device name cached by Windows | Absolve you of responsibility for your device |

For firmware, use the main project:
[stadia-xbox-controller-firmware](https://github.com/wxl0055/stadia-xbox-controller-firmware).

### Requirements

- Windows 10 / 11, **x64**
- No Python needed: download `StadiaBurn.exe` from [Releases](https://github.com/wxl0055/stadia-fuse-tool/releases/latest).
  Single file, bundles the runtime, libusb and the driver package.
- Two administrator confirmations are needed (driver install, name-cache cleanup). Burning itself does
  not require administrator rights.

### Usage (GUI)

1. Run `StadiaBurn.exe`.
2. **Enter SDP mode** (order matters):
   1. Unplug the USB cable;
   2. Hold the **Menu** button (the oval `···` button to the right of the D-pad) and plug the cable in;
   3. Release Menu after it is plugged in;
   4. Press **Menu + Assistant (round, four-color dots) + A + Y** together once.
3. The status line should read **"SDP mode · not fused"**.
   - If it reads **"SDP mode, but the driver is HIDClass"**: click **"Install USB driver"** (bottom left),
     accept the UAC prompt, then unplug and replug the controller (re-enter SDP if needed).
   - If it reads **"Normal mode"**: the key sequence failed, go back to step 2.
4. Click **"Burn fuse"** (bottom right) and type `REOPEN` in the dialog to confirm.
5. The chip resets itself, the product name becomes **`FR Blank RT Family`**, and the tool reports success.
6. The tool then offers to clean the stale Windows device name (so Device Manager stops showing `SP Blank`).

### Usage (CLI)

```powershell
StadiaBurn.exe --check                          # status only (also written to %TEMP%\stadia_burn_cli.txt)
StadiaBurn.exe --install-driver                 # install the WinUSB driver (admin)
StadiaBurn.exe --burn --yes                     # burn without the confirmation dialog
StadiaBurn.exe --clean-cache                    # clean the cached device name (admin)
StadiaBurn.exe --clean-cache --match "HID\VID_1FC9"   # only nodes matching a substring
```

Everything except `--burn` is read-only or only touches the driver/registry — never the eFuse.

### Verifying

| Check | Not fused | Fused |
|---|---|---|
| USB product string (live descriptor read) | `SP Blank RT Family` | `FR Blank RT Family` |
| SDP HAB mode report (report 0x03) | `0x12343412` (closed) | `0x56787856` (open / field return) |

Note: the name shown in Windows Device Manager is **cached at first install**, so it may still say
`SP Blank` after fusing. Trust the live product string the tool reads; use "clean name cache" to sync it.

### How it works

1. The SDP ROM writes incoming HID output reports into `sdp_hid_request` at **offset +3**, so up to three
   bytes overflow into the low three bytes of the `usb_device` pointer in the adjacent `sdp_dev` struct.
2. The payload points that pointer at forged `usb_device` / EHCI state structures placed inside the report
   buffer, so the ROM invokes our shellcode from the next transaction-complete interrupt.
3. The shellcode programs `FIELD_RETURN` (eFuse 0, bit 31) using the OCOTP timing registers, then calls
   `runBootloader()` to reset back into SDP. After the reset the ROM sees the fuse set and reports
   `FR Blank RT Family`.
4. On Windows the blocker was hidclass: it rejects a 2047-byte output report with an undeclared report ID.
   This tool therefore uses **WinUSB + pyusb to send `SET_REPORT` directly** (`0x21/0x09`,
   `wValue=0x02FF`, report ID as the first data byte) — byte-for-byte what upstream sends via hidapi on Linux.

### Known limitations

- **Driver dependency**: the SDP device must be bound to WinUSB. On a clean system it is HIDClass; use the
  built-in "install USB driver" button, or Zadig manually.
- **One command per session**: after a successful `WRITE_FILE`, another command in the same SDP session may
  time out (the IN reports are not fully drained after the data stage). It does not affect burning; power
  cycle and re-enter SDP.
- **The exe is unsigned**: SmartScreen or antivirus may block it on first run (a common PyInstaller
  false positive). Decide for yourself whether to allow it.
- **Verified on x64 only**; ARM64 untested, 32-bit Windows unsupported.

### Building

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyusb libusb-package pyinstaller
powershell -ExecutionPolicy Bypass -File .\build.ps1 -Python .\.venv\Scripts\python.exe
```

Output: `release\StadiaBurn.exe`. The exploit payload is embedded in `src/payload_data.py` and verified by
SHA256 at runtime; see `src/make_payload_data.py` to regenerate it.

### Related projects

| Project | Description |
|---|---|
| [stadia-xbox-controller-firmware](https://github.com/wxl0055/stadia-xbox-controller-firmware) | **Main project**: Xbox firmware and version notes |
| [stadia-xbox-flasher](https://github.com/wxl0055/stadia-xbox-flasher) | Windows flashing tool |
| [TommyLiu06/Stadia-Xbox-Firmware](https://github.com/TommyLiu06/Stadia-Xbox-Firmware) | Upstream: `.bin` firmware and the `nxp-sdp-overrun` exploit |

Order of use: **fuse with this tool first → then flash the main project's firmware**.

### Third-party components and licenses

| Component | License | Notes |
|---|---|---|
| This repository | GPL-3.0 | See `LICENSE` |
| nxp-sdp-overrun (payload and technique) | GPL-3.0 | © Thomas Hebb; payload generated by its `main.py` |
| libwdi-generated INF/CAT (`driver/`) | LGPL-3.0 | © Pete Batard; the driver itself is in-box `winusb.sys` |
| libusb-1.0 (`libusb-1.0.dll`) | LGPL-2.1 | Bundled unmodified |
| Python / Tcl/Tk (inside the exe) | PSF / BSD-style | Collected by PyInstaller |

See `NOTICE.md` for details. Redistribution must satisfy the licenses above (especially the GPL/LGPL
source-availability obligations).

### Tool statement

This section is the formal statement of the tool and has the same force as the risk notice above.

**1. Intended use.**
For personal study, security research, and handling Google Stadia controllers **you own**. It modifies the
chip configuration of your own device and involves no network service, account, or third-party data.

**2. Prohibited uses.**
Not for commercial refurbishing, bulk modification of devices you do not own, circumventing security
controls on someone else's device, or any use that violates applicable law. Using this tool on hardware
you have no right to modify is your own responsibility.

**3. Unofficial, unendorsed.**
A personal project with no affiliation, partnership, or authorization from Google, NXP, or the authors of
libwdi/Zadig. "Stadia", "Google", "NXP", "i.MX" and other names and trademarks belong to their respective
owners and are used here descriptively only.

**4. No warranty, limitation of liability.**
Provided under GPL-3.0 "AS IS", without any express or implied warranty, including merchantability,
fitness for a particular purpose, and non-infringement. The author is not liable for any direct or
indirect damages — device damage, data loss, voided warranty, business interruption, or legal disputes.

**5. Irreversibility.**
The burn writes a one-time eFuse and **cannot be undone**. Confirm that you accept permanently lifting the
signature check on this controller before running it. The tool requires you to type `REOPEN` before it
actually writes.

**6. No network, no telemetry.**
The tool makes no network requests and uploads no device information, serial numbers, or usage data. It
only reads and writes USB devices, the driver store, the device-name cache, and logs under `%TEMP%`
locally.

**7. Redistribution.**
Redistribution is allowed under GPL-3.0. Keep `LICENSE`, `NOTICE.md` and this statement, and take full
responsibility for your distribution.

**8. Acceptance.**
Downloading, building, or running this tool means you have read and accepted all of the above. If you do
not agree, stop using it and delete it immediately.

### Disclaimer

For study and for handling devices **you own** only. The author is not liable for any direct or indirect
damages, including but not limited to device damage, data loss, voided warranty, or violation of local law
or terms of service. **Using it means you understand and accept all of these risks.**
