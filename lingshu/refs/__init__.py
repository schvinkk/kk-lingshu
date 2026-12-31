"""refs：参考文献核验（Crossref 公开元数据 + DOI 核对 + 文内引用编号核对）。

只核验、不补写、不生成文献；网络失败明确标「未核验」。
"""

from .parse import (parse_references, parse_reference_text, extract_intext_citations,
                    title_similarity, has_cjk, DOI_RE)
from .verify import (verify_ref, verify_all, lookup_doi, search_crossref, NetworkError,
                     VERIFY_RULES, STATUS_CN, STATUS_ORDER)
from .pipeline import run_refs, structural_checks, check_citations
from .report import save_all, render_md, render_html

__all__ = ["parse_references", "parse_reference_text", "extract_intext_citations", "title_similarity", "has_cjk",
           "DOI_RE", "verify_ref", "verify_all", "lookup_doi", "search_crossref", "NetworkError",
           "VERIFY_RULES", "STATUS_CN", "STATUS_ORDER", "run_refs", "structural_checks", "check_citations",
           "save_all", "render_md", "render_html"]
