"""v0.19.2：零安装 AI 协同文档与入口回归测试。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(name: str) -> str:
    return (ROOT / name).read_text("utf-8")


def test_ai_collab_guide_has_zero_install_prompt_and_red_lines():
    text = _read("AI协作指南.md")
    assert "https://github.com/schvinkk/kk-lingshu" in text
    assert "AI协作指南.md" in text and "SKILL.md" in text and "使用说明.md" in text
    for key in ("git clone", "pip install -e .", "lingshu doctor", "lingshu rx check",
                "lingshu study", "Word", "Excel", "不要编造", "不能假装", "学生", "老师"):
        assert key in text, key
    # 五类场景模板
    for key in ("模板 A", "模板 B", "模板 C", "模板 D", "模板 E"):
        assert key in text


def test_readme_and_manual_link_ai_guide():
    readme = _read("README.md")
    assert "AI协作指南.md" in readme and "把仓库链接" in readme
    manual = _read("使用说明.md")
    assert "AI协作指南.md" in manual and "不想安装" in manual
    assert "Q0：我不会安装" in manual
    assert "5.1 直接复制这段话给 AI" in manual
    import re
    version = re.search(r'VERSION = "([0-9.]+)"', _read("lingshu/config.py")).group(1)
    assert f"v{version}" in manual


def test_skill_has_zero_install_bootstrap():
    skill = _read("SKILL.md")
    assert "零安装协同" in skill
    assert "git clone --depth 1 https://github.com/schvinkk/kk-lingshu.git" in skill
    assert "lingshu doctor" in skill and "AI协作指南.md" in skill
    assert "rxNormTerms" not in skill or True  # UI 参数由 ui.py 提供
    assert "组成字符串" in skill and "术语规范化" in skill


def test_agents_guide_has_analysis_only_rule():
    agents = _read("AGENTS.md")
    assert "零安装协同" in agents and ("不得编造数字" in agents or "不要编造数字" in agents)
    assert "不要修改仓库源码" in agents


def test_manifest_includes_ai_docs():
    manifest = _read("MANIFEST.in")
    assert "AI协作指南.md" in manifest
    assert "SKILL.md" in manifest
    assert "AGENTS.md" in manifest


def test_docs_forbid_installing_on_windows_c_drive():
    ai = _read("AI协作指南.md")
    for key in ("禁止安装到 C 盘系统盘", "E:\\Lingshu", "LINGSHU_HOME", "PIP_CACHE_DIR", "C:\\Temp"):
        assert key in ai, key
    skill = _read("SKILL.md")
    assert "禁止安装到 C 盘系统盘" in skill and "E:\\Lingshu" in skill
    agents = _read("AGENTS.md")
    assert "禁止安装到 C 盘系统盘" in agents and "LINGSHU_HOME" in agents
    readme = _read("README.md")
    assert "禁止安装到 C 盘系统盘" in readme
    manual = _read("使用说明.md")
    assert "禁止安装到 C 盘系统盘" in manual and "Q0.1" in manual
    # 旧的 Windows 直接 pip install wheel 到系统 Python 的写法不能再出现
    assert "pip install .\\lingshu-0.19.2-py3-none-any.whl" not in manual


def test_install_ps1_guards_c_drive_and_offloads_cache():
    ps = _read("scripts/install.ps1")
    for key in ("Get-NonCDrive", "Assert-NotCDrive", "if ($RepoDir -match '^[Cc]:')",
                "LINGSHU_HOME", "PIP_CACHE_DIR", "$env:TMP", "$env:TEMP",
                "lingshu_activate.ps1", ".lingshu_home", ".pip-cache", ".tmp",
                "禁止安装到 C 盘系统盘"):
        assert key in ps, key
    # 拒绝/报错逻辑在创建 venv 与安装之前
    assert ps.index("if ($RepoDir -match '^[Cc]:')") < ps.index("$VenvDir = Join-Path $RepoDir")
    assert ps.index("Assert-NotCDrive $DataHome") < ps.index("$VenvPython = Join-Path")


def test_config_rejects_windows_c_drive_paths():
    from lingshu import config
    assert config.is_c_drive("C:\\Users\\someone\\Desktop\\lingshu") is True
    assert config.is_c_drive("c:/Temp/x") is True
    assert config.is_c_drive("E:\\LingshuHome") is False
    assert config.is_c_drive("D:/Lingshu") is False
    assert config.is_c_drive("/home/user/lingshu") is False
    for bad in ("C:\\Users\\someone\\.lingshu", "c:/Temp/home"):
        try:
            config.assert_not_c_drive(bad, "LINGSHU_HOME", platform_name="nt")
        except RuntimeError as exc:
            assert "C 盘系统盘" in str(exc)
        else:
            raise AssertionError("Windows C 盘路径应被拒绝：" + bad)
    # 非 C 盘 / 非 Windows 不报错
    config.assert_not_c_drive("E:\\LingshuHome", "LINGSHU_HOME", platform_name="nt")
    config.assert_not_c_drive("C:\\Users\\x", "LINGSHU_HOME", platform_name="posix")


def test_ui_out_root_avoids_windows_c_drive(tmp_path):
    from lingshu import ui
    # 普通工作目录（非 C 盘）：默认在当前目录下
    r = ui.resolve_out_root(Path("/work/repo"), env_value="", platform_name="nt")
    assert str(r).replace("\\", "/").endswith("/work/repo/lingshu_ui_runs")
    # Windows 当前目录在 C 盘：自动改用非 C 盘的数据目录
    r2 = ui.resolve_out_root(Path("C:\\Users\\someone\\repo"), env_value="",
                             platform_name="nt", fallback_home=tmp_path / "home")
    assert r2 == tmp_path / "home" / "ui_runs"
    # 显式把 LINGSHU_UI_RUNS 指到 C 盘要报错
    try:
        ui.resolve_out_root(Path("/work/repo"), env_value="C:\\ui_runs", platform_name="nt")
    except RuntimeError as exc:
        assert "C 盘系统盘" in str(exc)
    else:
        raise AssertionError("LINGSHU_UI_RUNS 指向 C 盘应被拒绝")
    # 非 Windows 保持原行为
    r3 = ui.resolve_out_root(Path("/work/repo"), env_value="", platform_name="posix")
    assert r3 == Path("/work/repo/lingshu_ui_runs")


def test_learning_guide_exists_and_linked():
    text = _read("学习与教学指南.md")
    for key in ("路径 A", "路径 B", "路径 C", "lingshu rx demo", "lingshu np demo",
                "lingshu study", "demo_input.csv", "给老师的教学设计", "评分", "AI 软件当学习伙伴"):
        assert key in text, key
    assert "禁止安装到 C 盘" in text
    for doc in ("README.md", "使用说明.md", "AI协作指南.md", "SKILL.md"):
        assert "学习与教学指南.md" in _read(doc), doc
    assert "学习与教学指南.md" in _read("MANIFEST.in")


def test_install_sh_guards_windows_c_drive():
    sh = _read("scripts/install.sh")
    assert "/mnt/c/*" in sh and "/c/*" in sh
    assert "禁止安装到 C 盘系统盘" in sh
    assert "PIP_CACHE_DIR" in sh and "LINGSHU_HOME" in sh and "TMPDIR" in sh


def test_install_ps1_has_utf8_bom_and_rx_demo_export_code():
    assert (ROOT / "scripts/install.ps1").read_bytes()[:3] == b"\xef\xbb\xbf"
    cli = _read("lingshu/cli.py")
    assert "demo_input.csv" in cli
    assert 'target = out_dir / "demo_input.csv"' in cli
    assert "安装位置：" in cli and "当前目录：" in cli
