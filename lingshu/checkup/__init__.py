"""投稿前总检（checkup）：汇总论文素材包、参考文献核验与可选的数字溯源，一张终检清单。"""

from .core import run_checkup, STATUS_CN, GROUPS  # noqa: F401

__all__ = ["run_checkup", "STATUS_CN", "GROUPS"]
