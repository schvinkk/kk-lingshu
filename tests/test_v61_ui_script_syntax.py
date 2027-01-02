"""v0.61.0 · UI 前端脚本防线：语法可解析、事件处理器齐全、DOM id 与页签映射自洽。

背景：v0.36.0 添加 ⑫ 文化资源保护页签时，把 `async function runCheckup(){` 函数头弄丢、
又混进两行 `showTab()` 的错位代码，整段 <script> 因顶层 await 语法错误被浏览器整体丢弃，
导致 14 个页签全部点不动。本文件用静态检查把这一类问题拦在发布前：

1. 有 node 时，用 `node --check` 对抽取出的内联脚本做真正的语法解析（无 node 则 skip）；
2. 无论有没有 node，都检查 HTML 里每个 onclick/onchange 处理器都在脚本里有定义；
3. 检查脚本引用的每个 getElementById id 都真实存在于 HTML；
4. 检查 showTab() 的每个页签 ↔ 面板映射都存在，且 tabX 都会切换 on 状态；
5. 检查脚本里 postJSON('/api/...') 用到的每个接口，后端 do_POST 都有路由。
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _page_and_script() -> tuple[str, str]:
    src = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    start = src.index('_PAGE = r"""') + len('_PAGE = r"""')
    html = src[start:src.index('"""', start)]
    script = html[html.index("<script>") + len("<script>"):html.rindex("</script>")]
    return html, script


def _handler_defs(script: str) -> set[str]:
    names = set(re.findall(r"(?:async\s+)?function\s+([A-Za-z_$][\w$]*)", script))
    names |= set(re.findall(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function\b|\()", script))
    return names


def test_ui_script_passes_node_syntax_check(tmp_path):
    """整段内联 <script> 必须能被 JS 引擎解析（兼容浏览器非 module 脚本语义）。"""
    node = shutil.which("node")
    if not node:
        pytest.skip("未找到 node，跳过 JS 语法解析检查（其余静态检查仍生效）")
    _html, script = _page_and_script()
    js = tmp_path / "lingshu_ui_inline.js"
    js.write_text(script, encoding="utf-8")
    proc = subprocess.run([node, "--check", str(js)], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, (
        "内联 <script> 语法解析失败（浏览器会整段丢弃脚本，所有页签/按钮都会失效）：\n"
        + (proc.stderr or proc.stdout)
    )


def test_ui_inline_handlers_all_defined():
    """HTML 中每个 onclick/onchange 调用的函数，脚本里都必须有定义。"""
    html, script = _page_and_script()
    called: set[str] = set()
    for attr in re.findall(r'on(?:click|change)="([^"]+)"', html):
        called |= set(re.findall(r"([A-Za-z_$][\w$]*)\s*\(", attr))
    defined = _handler_defs(script)
    missing = sorted(n for n in called if n not in defined)
    assert not missing, f"HTML 引用了但脚本里没有定义的函数：{missing}"


def test_ui_getelementbyid_ids_exist():
    html, script = _page_and_script()
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    used = set(re.findall(r"getElementById\('([^']+)'\)", script))
    used |= set(re.findall(r'getElementById\("([^"]+)"\)', script))
    missing = sorted(used - ids)
    assert not missing, f"脚本引用了 HTML 里不存在的 id：{missing}"


def test_ui_tabs_map_to_panels_and_toggle_state():
    html, script = _page_and_script()
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    m = re.search(r"const map = \{([^}]+)\}", script)
    assert m, "showTab() 里找不到 panel 映射表 const map = {...}"
    mapping = dict(re.findall(r"(\w+):\s*'([^']+)'", m.group(1)))
    assert mapping, "panel 映射表为空"

    # 每个页签按钮 showTab('x') 的 x 必须在映射表里，且映射到的面板存在
    for key in re.findall(r"showTab\('([^']+)'\)", html):
        assert key in mapping, f"页签 showTab('{key}') 没有对应的面板映射"
    for panel in mapping.values():
        assert panel in ids, f"面板 {panel} 不存在"
    assert "panelNP" in ids and "tabNP" in ids

    # 每个页签按钮的 id 都要在 showTab 里切换 on 状态
    for tab_id in re.findall(r'id="(tab\w+)"', html):
        assert f"'{tab_id}'" in script and f"getElementById('{tab_id}').classList.toggle('on'" in script, (
            f"页签 {tab_id} 没有在 showTab() 里切换 on 状态"
        )


def test_ui_post_endpoints_have_backend_routes():
    _html, script = _page_and_script()
    src = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    endpoints = set(re.findall(r"postJSON\('/api/([^']+)'", script))
    assert endpoints, "脚本里没有找到任何 /api/ 调用"
    for ep in sorted(endpoints):
        assert f'"/api/{ep}"' in src, f"前端调用了 /api/{ep}，但后端没有对应路由"
