# Stadia 手柄熔断工具（Windows）

给 Google Stadia 手柄（i.MX RT1060）**永久烧掉 `FIELD_RETURN` eFuse**，让它进入 field return 状态。
只做熔断，不改固件——熔断后手柄仍用原厂签名固件正常启动，功能不变。

> 上游原理来自 [nxp-sdp-overrun](https://github.com/tommyliu06/Stadia-Xbox-Firmware)（作者 Thomas Hebb，
> GPL-3.0）。本项目只是把它在 Windows 上跑通、做成单文件 GUI，并补上驱动安装与名称缓存清理。

---

## ⚠️ 风险提示（务必先读完）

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

---

## 它做什么 / 不做什么

| 做 | 不做 |
|---|---|
| 烧 `FIELD_RETURN` eFuse，解除签名校验 | 不刷固件、不改按键/协议/回报率 |
| 检测手柄是否已在 SDP 模式、是否已熔断 | 不备份、不恢复、不回滚（熔断本身做不到） |
| 新机器上一键装 WinUSB 驱动 | 不碰其他 USB 设备 |
| 清理 Windows 缓存的旧设备名 | 不免除你自己对设备的责任 |

想把手柄刷成 Xbox 模式或修蓝牙震动，请用上游仓库的固件与刷写工具（那一步需要 Linux，或另行准备驱动）。

## 运行环境

- Windows 10 / 11，**x64**
- 不需要安装 Python：从 [Releases](https://github.com/wxl0055/stadia-fuse-tool/releases/latest)
  下载 `StadiaBurn.exe`，单文件，已内置运行时、libusb 和驱动包
- 需要两次管理员确认（装驱动、清理名称缓存），熔断本身不需要管理员

## 使用（图形界面）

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
6. 熔断后工具会问要不要顺手清掉 Windows 里缓存的旧设备名（就是让设备管理器别再显示 `SP Blank`）。

## 使用（命令行）

```powershell
StadiaBurn.exe --check                          # 只看状态（结果同时写 %TEMP%\stadia_burn_cli.txt）
StadiaBurn.exe --install-driver                 # 装 WinUSB 驱动（需管理员）
StadiaBurn.exe --burn --yes                     # 直接熔断，不弹确认
StadiaBurn.exe --clean-cache                    # 清理名称缓存（需管理员）
StadiaBurn.exe --clean-cache --match "HID\VID_1FC9"   # 只清匹配子串的节点
```

`--burn` 之外都只读或只改驱动/注册表，不碰 eFuse。

## 验证

| 检查 | 未熔断 | 已熔断 |
|---|---|---|
| USB 产品名（实时读字符串描述符） | `SP Blank RT Family` | `FR Blank RT Family` |
| SDP HAB 模式报告（report 0x03） | `0x12343412`（closed） | `0x56787856`（open / field return） |

注意：Windows 设备管理器里的名字是**首次安装时缓存的**，熔断后可能仍显示 `SP Blank`，
以工具读到的实时产品名为准；可用「清理名称缓存」让它同步。

## 它到底怎么工作

1. SDP 设备的 ROM 固件把 HID 输出报告写进 `sdp_hid_request` 缓冲区时，**写到了 +3 偏移**，
   最多溢出 3 字节，正好覆盖相邻的 `sdp_dev` 结构里的 `usb_device` 指针低 3 字节。
2. 利用载荷把该指针指向报告缓冲区内的伪造 `usb_device` / EHCI 状态结构，让 ROM 在下一轮
   事务完成中断里调用我们的 shellcode。
3. shellcode 按 OCOTP 时序烧写 `FIELD_RETURN`（eFuse 0 的 bit 31），然后调 `runBootloader()`
   复位回 SDP。复位后 ROM 读到熔丝已置位，产品名变成 `FR Blank RT Family`。
4. Windows 上原本卡住的是 hidclass：它会拦下 2047 字节、报告 ID 未声明的输出报告。
   本工具改用 **WinUSB + pyusb 直接发 `SET_REPORT` 控制传输**（`0x21/0x09`，`wValue=0x02FF`，
   报告 ID 作为数据首字节），与上游在 Linux 上通过 hidapi 发出的字节流完全一致。

## 已知限制 / 坑

- **驱动依赖**：SDP 设备必须是 WinUSB。全新系统上是 HIDClass，需要工具里的「安装 USB 驱动」或手动 Zadig。
- **一次会话一条命令**：成功 `WRITE_FILE` 之后，同一 SDP 会话里再发命令可能超时（数据阶段后没清 IN 报告）。
  不影响熔断；断电重进 SDP 即可。
- **exe 未签名**：首次运行可能被 SmartScreen 或杀软拦（PyInstaller 单文件常见误报），自行判断是否放行。
- **只在 x64 上验证过**；ARM64 未测，32 位 Windows 不支持。

## 构建

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyusb libusb-package pyinstaller
.\build.ps1 -Python .\.venv\Scripts\python.exe
```

产物在 `release\StadiaBurn.exe`。载荷已内嵌（`src/payload_data.py`，运行时校验 SHA256），
重新生成见 `src/make_payload_data.py`。

## 第三方组件与许可

| 组件 | 许可 | 说明 |
|---|---|---|
| 本仓库代码 | GPL-3.0 | 见 `LICENSE` |
| nxp-sdp-overrun（载荷与原理） | GPL-3.0 | © Thomas Hebb；载荷由其 `main.py` 生成 |
| libwdi 生成的 INF/CAT（`driver/`） | LGPL-3.0 | © Pete Batard；驱动本体为 Windows 自带 `winusb.sys` |
| libusb-1.0（`libusb-1.0.dll`） | LGPL-2.1 | 原样打包，未修改 |
| Python / Tcl/Tk（打包进 exe） | PSF / BSD 类 | 由 PyInstaller 打包 |

详见 `NOTICE.md`。若你要再分发本工具，请一并满足上述许可（尤其 GPL/LGPL 的源码提供义务）。

## 工具声明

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

## 免责声明

本项目仅供学习与处置**你自己拥有**的设备。作者不对任何直接或间接损失负责，包括但不限于设备损坏、
数据丢失、保修失效、违反当地法律或服务条款。**使用即表示你已理解并接受上述全部风险。**
