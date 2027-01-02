"""pytest 全局配置：测试模式豁免兑换码门禁（仅测试环境；真实 CLI 仍强制校验）。"""
import os
from pathlib import Path
from runpy import run_path

os.environ.setdefault("LINGSHU_TEST_MODE", "1")


def pytest_sessionstart(session):
    """Create ignored, synthetic example workbooks required by the integration tests."""
    root = Path(__file__).resolve().parents[1]
    ethnic_example = root / "examples" / "ethnic" / "示例_民族医记录.xlsx"
    if not ethnic_example.exists():
        generator = root / "examples" / "ethnic" / "make_example.py"
        run_path(str(generator))["main"]()
