"""ethnic_medicine：民族医药数据契约、体系内子图谱、三名锚定、跨体系映射、体系内方剂分析。

支持体系：tibetan（藏医）/ mongolian（蒙医）/ uyghur（维医）/ dai（傣医）/ other。
所有内置词表均为教学整理【待核实】；映射不等于等价；不编造、不推断、不默认合并。
"""

from .vocab import SYSTEMS, MAPPING_TYPES, CONFIDENCE
from .contract import read_ethnic, validate, Contract, Issue, downstream_gate
from .subgraph import build_subgraph
from .mapping import compile_mappings, cross_mapping_view, triple_name_anchor, merge_guard
from .formula import formula_in_system
from .guard import guard as ethnic_guard, require_clean, write_audit_log
from .pipeline import run_ethnic
from .report import save_all, render_md, render_html

__all__ = ["SYSTEMS", "MAPPING_TYPES", "CONFIDENCE", "read_ethnic", "validate", "Contract", "Issue",
           "downstream_gate", "build_subgraph", "compile_mappings", "cross_mapping_view",
           "triple_name_anchor", "merge_guard", "formula_in_system", "ethnic_guard", "require_clean",
           "write_audit_log", "run_ethnic", "save_all", "render_md", "render_html"]
