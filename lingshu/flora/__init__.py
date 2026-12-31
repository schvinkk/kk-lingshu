"""flora：药用植物与中药资源研究模块。

覆盖分类鉴定、遗传多样性、生理品质、生态适生、栽培、代谢成分、微生物组、育种、
保护评估、采收加工、生物技术、民族植物学 12 个研究类型，全部走同一套确定性统计内核。

用法（CLI）：``lingshu flora types`` / ``lingshu flora init`` / ``lingshu flora check`` / ``lingshu flora run``
"""

from __future__ import annotations

from .analyses import RunResult, run_analysis
from .contract import ERRORS, validate
from .species import list_species, normalize_species, species_card
from .types import TYPES, get, table

__all__ = ["RunResult", "run_analysis", "validate", "ERRORS", "TYPES", "get", "table",
           "normalize_species", "species_card", "list_species"]
