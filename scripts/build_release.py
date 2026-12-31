# -*- coding: utf-8 -*-
"""一键构建 Release 附件：wheel + sdist + bundle（使用包）。

产物（dist/）：
- lingshu-<ver>-py3-none-any.whl     pip 可直接安装
- lingshu-<ver>.tar.gz               源码包
- lingshu-<ver>-bundle.zip           使用包：wheel + sdist + 使用说明 + AI 协作指南 + 学习与教学指南 + SKILL/AGENTS + 安装脚本 + 示例模板

用法：
    python scripts/build_release.py            # 只构建
    python scripts/build_release.py --upload   # 构建后上传到对应版本的 GitHub Release（需 gh 已登录）
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def _version() -> str:
    m = re.search(r'VERSION = "([0-9.]+)"', (ROOT / "lingshu" / "config.py").read_text("utf-8"))
    if not m:
        raise SystemExit("读不到 lingshu/config.py 的 VERSION")
    return m.group(1)


def _run(cmd, cwd=ROOT):
    print("$", " ".join(str(c) for c in cmd))
    r = subprocess.run(cmd, cwd=str(cwd))
    if r.returncode != 0:
        raise SystemExit(f"命令失败（{r.returncode}）：{' '.join(str(c) for c in cmd)}")


def _pick_python() -> str:
    """找一个带 build + setuptools + wheel 的解释器。

    注意：cwd 必须在仓库外（这里用 dist/）——仓库根目录有个历史遗留的 `build/` 文件夹，
    在仓库根目录跑 `python -m build` 会把它当成包而报 "No module named build.__main__"。
    """
    DIST.mkdir(parents=True, exist_ok=True)   # 首次构建时 dist/ 可能不存在
    cands = [shutil.which("python3"), sys.executable, str(ROOT / ".venv" / "bin" / "python")]
    for c in cands:
        if not c:
            continue
        r = subprocess.run([c, "-c", "import build, setuptools, wheel"], cwd=str(DIST),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode == 0:
            return c
    raise SystemExit("找不到带 build/setuptools/wheel 的 Python（pip install build setuptools wheel）")


def build() -> dict:
    ver = _version()
    py = _pick_python()
    DIST.mkdir(parents=True, exist_ok=True)
    # 清掉旧版本的本版本产物，避免重复上传
    for pat in (f"lingshu-{ver}-*", f"lingshu-{ver}.tar.gz"):
        for p in DIST.glob(pat):
            p.unlink()
    _run([py, "-m", "build", "--no-isolation", str(ROOT), "--outdir", str(DIST)], cwd=DIST)

    wheel = DIST / f"lingshu-{ver}-py3-none-any.whl"
    sdist = DIST / f"lingshu-{ver}.tar.gz"
    if not wheel.exists() or not sdist.exists():
        raise SystemExit(f"没找到构建产物：{wheel.name} / {sdist.name}")

    bundle = DIST / f"lingshu-{ver}-bundle.zip"
    top = f"lingshu-{ver}-bundle"
    items = [
        "使用说明.md", "AI协作指南.md", "学习与教学指南.md", "SKILL.md", "AGENTS.md",
        "README.md", "LICENSE",
    ]
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
        for name in items:
            p = ROOT / name
            if p.exists():
                z.write(p, f"{top}/{name}")
        for sub in ("scripts/install.ps1", "scripts/install.sh", "examples/处方模板.csv", "examples/疾病靶点示例.txt"):
            p = ROOT / sub
            if p.exists():
                z.write(p, f"{top}/{sub}")
        z.write(wheel, f"{top}/dist/{wheel.name}")
        z.write(sdist, f"{top}/dist/{sdist.name}")
        z.writestr(
            f"{top}/先读我.txt",
            "灵素 Lingshu 使用包（bundle）\r\n"
            "1. 先读 使用说明.md（不想自己装就把 README 里的仓库链接和这份说明一起发给 AI 助手）；\r\n"
            f"2. 安装：在非 C 盘的 E:/D: 虚拟环境里 pip install dist/lingshu-{ver}-py3-none-any.whl；\r\n"
            "3. 不要装到 C 盘系统盘；\r\n"
            "4. 本包只含安装包与文档，不替代任何真实数据的分析结果。\r\n",
        )
    return {"version": ver, "wheel": wheel, "sdist": sdist, "bundle": bundle}


def upload(info: dict) -> None:
    tag = f"v{info['version']}"
    for key in ("wheel", "sdist", "bundle"):
        _run(["gh", "release", "upload", tag, str(info[key]), "--repo", "schvinkk/kk-lingshu", "--clobber"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--upload", action="store_true", help="构建后上传到 GitHub Release（gh 需已登录）")
    a = ap.parse_args()
    info = build()
    print("\n".join(f"{k}: {v}" for k, v in info.items()))
    if a.upload:
        upload(info)
