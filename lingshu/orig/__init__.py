"""原创性自检模块（orig）：中文学术写作的 AI 风格自检 + 查重自查 + 改写建议。

定位（必须与报告一起被读到）：

- **不是官方检测器**：知网 AIGC / 维普 / Turnitin 用的是未公开的专有模型，任何人无法本地复现；
- 本模块做的是**可解释的风格学（stylometry）自检**：把"读起来像不像模板生成"拆成可数的特征
  （句长波动、模板词密度、具体信息密度、重复 n-gram、段长均匀度……），给分理由逐条列出；
- **查重自查**走公开的 n-gram shingle 口径（中文默认连续 13 字，对应知网等公开描述的标红阈值），
  只与用户自己提供的语料比对，语料不出本机；
- **改写**只做不改变事实的句法级调整（拆长句、去空泛修饰、去模板连接词），并对数字/基因名/单位/引文
  做**守恒校验**——改动前后受保护 token 必须一一对应，否则回滚该句。
"""

from __future__ import annotations

from .ai_style import analyze_style, features_table, score_text
from .report import write_reports
from .rewrite import protected_tokens, rewrite_text, suggestions_for
from .similarity import check_similarity, internal_duplicates
from .text import read_doc_text, split_paragraphs, split_sentences

__all__ = [
    "analyze_style", "score_text", "features_table",
    "check_similarity", "internal_duplicates",
    "rewrite_text", "suggestions_for", "protected_tokens",
    "read_doc_text", "split_paragraphs", "split_sentences", "write_reports",
]
