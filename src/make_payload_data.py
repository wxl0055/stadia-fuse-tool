"""从 nxp-sdp-overrun 生成 payload_data.py（把载荷 base64 内嵌进源码）。

用法（需要 clone 上游仓库并装好 keystone-engine）：
    python make_payload_data.py --upstream C:\\path\\to\\Stadia-Xbox-Firmware --out src\\payload_data.py

上游：https://github.com/tommyliu06/Stadia-Xbox-Firmware 里的 nxp-sdp-overrun/
原作者：Thomas Hebb（GPL-3.0）
"""
import argparse
import base64
import hashlib
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path


def gen(upstream: Path, permanent: bool, python: str) -> bytes:
    workdir = upstream / "nxp-sdp-overrun"
    script = workdir / "main.py"
    if not script.exists():
        sys.exit(f"找不到 {script}")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "payload.bin"
        cmd = [python, str(script)]
        if permanent:
            cmd.append("--permanent")
        cmd += ["-w", str(out)]
        subprocess.run(cmd, cwd=workdir, check=True)
        return out.read_bytes()


def block(data: bytes) -> str:
    encoded = base64.b64encode(data).decode("ascii")
    return "\n".join('    "%s"' % line for line in textwrap.wrap(encoded, 96))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", required=True, help="Stadia-Xbox-Firmware 仓库路径")
    parser.add_argument("--out", default=str(Path(__file__).with_name("payload_data.py")))
    parser.add_argument("--python", default=sys.executable)
    args = parser.parse_args()

    upstream = Path(args.upstream)
    perm = gen(upstream, True, args.python)
    romc = gen(upstream, False, args.python)

    parts = [
        "# 由 make_payload_data.py 生成，勿手改。",
        "# 载荷来自 nxp-sdp-overrun/main.py（--permanent 与默认 ROMC 两版）。",
        "import base64",
        "",
        'SHA256_PERMANENT = "%s"' % hashlib.sha256(perm).hexdigest(),
        'SHA256_ROMC = "%s"' % hashlib.sha256(romc).hexdigest(),
        "",
        "_B64_PERMANENT = (",
        block(perm),
        ")",
        "",
        "_B64_ROMC = (",
        block(romc),
        ")",
        "",
        "PERMANENT = base64.b64decode(_B64_PERMANENT)",
        "ROMC = base64.b64decode(_B64_ROMC)",
        "",
    ]
    Path(args.out).write_text("\n".join(parts), encoding="utf-8")
    print(f"wrote {args.out} (permanent {len(perm)}B, romc {len(romc)}B)")


if __name__ == "__main__":
    main()
