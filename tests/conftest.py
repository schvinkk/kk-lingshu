"""pytest 全局配置：测试模式豁免兑换码门禁（仅测试环境；真实 CLI 仍强制校验）。"""
import os

os.environ.setdefault("LINGSHU_TEST_MODE", "1")
