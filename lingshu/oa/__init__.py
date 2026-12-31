"""灵素开放获取全文定位（oa）：OpenAlex + Europe PMC 公开接口，找合法的免费全文链接。"""
from .lookup import locate_ref, run_oa

__all__ = ["run_oa", "locate_ref"]
