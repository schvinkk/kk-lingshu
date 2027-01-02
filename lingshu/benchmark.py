"""跨工具结果对照（benchmark，v0.17）。

用途：把灵素的输出（如共同靶点基因集）与其他平台/论文的参考结果（CSV/XLSX/TXT 基因列表）
做集合比较，输出重叠度、Jaccard、精确率/召回率/F1（把参考集当作金标准时）与差异清单。

诚实边界：
- 不做任何“谁更准”的断言——参考平台的数据版本、成分筛选口径（OB/DL）、靶点预测算法不同，
  差异本身是需要解释的现象；本模块只给出可复现的数字与差异清单。
- 参考文件由用户提供（例如从 TCMNPAS / HerbiV / BATMAN-TCM 2.0 / 论文附表导出的基因列表），
  灵素不内置、不重新分发第三方结果，也不抓取其接口。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

import pandas as pd

from .config import APP_CN, APP_NAME, VERSION

GENE_COL_CANDIDATES = [
    "gene", "Gene", "GENE", "gene_symbol", "Gene.symbol", "GeneSymbol", "symbol", "Symbol",
    "target", "Target", "gene_name", "Gene.name", "hgnc_symbol", "HGNC.symbol",
]
NAME_COL_CANDIDATES = ["name", "compound_name", "Molecule.name", "molecule_name", "compound", "herb", "药味", "成分"]


def _read_table(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(path)
    if suffix in (".txt", ".tsv"):
        # 先按制表符，再退化到单列文本
        try:
            df = pd.read_csv(path, sep="\t")
            if df.shape[1] > 1:
                return df
        except Exception:
            pass
        lines = [ln.strip() for ln in path.read_text("utf-8", errors="ignore").splitlines() if ln.strip()]
        # 跳过常见表头
        if lines and lines[0].lower() in ("gene", "genes", "symbol", "target", "gene_symbol"):
            lines = lines[1:]
        return pd.DataFrame({"gene": lines})
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return pd.read_csv(path, encoding=enc)
        except UnicodeDecodeError:
            continue
        except Exception:
            break
    raise ValueError(f"无法读取参考文件：{path}")


def _pick_col(df: pd.DataFrame, candidates: Sequence[str]) -> Optional[str]:
    lower = {str(c).strip().lower(): c for c in df.columns}
    for cand in candidates:
        if cand.lower() in lower:
            return lower[cand.lower()]
    return None


def extract_values(
    path: str | Path,
    kind: str = "shared_targets",
    explicit_col: Optional[str] = None,
    *,
    return_column: bool = False,
) -> Union[List[str], Tuple[List[str], str]]:
    """从参考文件抽出比较值列表；可选返回实际选中的列名用于溯源。"""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"找不到参考文件：{p}")
    df = _read_table(p)
    col = explicit_col or _pick_col(df, NAME_COL_CANDIDATES if kind == "compounds" else GENE_COL_CANDIDATES)
    if col is None:
        # 退化：若只有一列直接用；否则把第一列当作值列
        col = df.columns[0] if len(df.columns) else None
    if col is None:
        raise ValueError(f"参考文件没有可识别的列：{p}")
    if col not in df.columns:
        raise ValueError(f"参考文件 {p} 不包含指定列 {col}；可用列：{list(df.columns)}")
    vals = df[col].dropna().astype(str).str.strip()
    vals = vals[(vals != "") & (~vals.str.lower().isin(("nan", "none", "na", "-")))]
    if kind != "compounds":
        vals = vals.str.upper()
    else:
        vals = vals.str.casefold()
    values = list(dict.fromkeys(vals.tolist()))
    return (values, str(col)) if return_column else values


def ours_values(run_dir: str | Path, kind: str = "shared_targets") -> List[str]:
    """从灵素 np 输出目录提取我方集合（与参考集同口径）。"""
    run = Path(run_dir)
    tables = run / "tables" if (run / "tables").exists() else run
    if kind == "shared_targets":
        p = tables / "shared_targets.csv"
        col = "gene"
    elif kind == "disease_targets":
        p = tables / "disease_targets.csv"
        col = "gene"
    elif kind == "ppi_nodes":
        p = tables / "ppi_nodes.csv"
        col = "gene"
    elif kind == "hub_genes":
        p = tables / "hub_genes.csv"
        col = "gene"
    elif kind == "compounds":
        p = tables / "compounds.csv"
        col = "name"
    else:
        raise ValueError(f"不支持的 --kind：{kind}（可选 shared_targets/disease_targets/ppi_nodes/hub_genes/compounds）")
    if not p.exists():
        raise FileNotFoundError(f"灵素结果缺少 {p}，请确认 --run 指向 np 输出目录且已运行成功")
    df = pd.read_csv(p)
    if col not in df.columns:
        raise ValueError(f"{p} 缺少列 {col}，实际列：{list(df.columns)}")
    vals = df[col].dropna().astype(str).str.strip()
    vals = vals[vals != ""]
    vals = vals.str.upper() if kind != "compounds" else vals.str.casefold()
    return list(dict.fromkeys(vals.tolist()))


def compare_sets(ours: Iterable[str], ref: Iterable[str]) -> Dict:
    """集合比较。把 ref 当作参考/金标准时：precision=交集/我方，recall=交集/参考，F1 为二者调和平均。"""
    o = {str(x).strip() for x in ours if str(x).strip()}
    r = {str(x).strip() for x in ref if str(x).strip()}
    inter = o & r
    union = o | r
    n_o, n_r, n_i = len(o), len(r), len(inter)
    precision = n_i / n_o if n_o else 0.0
    recall = n_i / n_r if n_r else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {
        "n_ours": n_o, "n_ref": n_r, "n_intersection": n_i,
        "n_only_ours": len(o - r), "n_only_ref": len(r - o),
        "jaccard": round(n_i / len(union), 4) if union else 0.0,
        "overlap_coefficient": round(n_i / min(n_o, n_r), 4) if (n_o and n_r) else 0.0,
        "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
        "only_ours": sorted(o - r), "only_ref": sorted(r - o), "intersection": sorted(inter),
    }


def parse_ref_spec(spec: str) -> Tuple[str, str]:
    """解析 ``--ref 名称=路径``；没有等号时名称取文件名。"""
    if "=" in spec:
        name, path = spec.split("=", 1)
        name = name.strip() or Path(path).stem
        return name, path.strip()
    p = Path(spec)
    return p.stem, spec



def _sha256_file(path: Path) -> str:
    """流式计算源文件 SHA-256，避免将大型参考表整体读入内存。"""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _run_context(run_dir: Path) -> Dict:
    """提取灵素运行上下文，不把完整大型 manifest 原样复制进 benchmark。"""
    manifest_path = run_dir / "run_manifest.json"
    if not manifest_path.exists():
        return {"manifest_available": False, "manifest_sha256": ""}
    try:
        data = json.loads(manifest_path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"manifest_available": False, "manifest_sha256": _sha256_file(manifest_path),
                "manifest_parse_error": True}
    return {
        "manifest_available": True,
        "manifest_sha256": _sha256_file(manifest_path),
        "tool": data.get("tool"),
        "version": data.get("version"),
        "generated_at": data.get("generated_at"),
        "params": data.get("params") or {},
        "data_sources": data.get("data_sources") or [],
        "counts": data.get("counts") or {},
    }


def run_benchmark(
    run_dir: str | Path,
    refs: Sequence[str],
    out: str | Path,
    kind: str = "shared_targets",
    ref_col: Optional[str] = None,
) -> Dict:
    """对多个参考集逐一比较，输出汇总表、Markdown 报告、差异清单与 JSON 清单。"""
    if not refs:
        raise ValueError("至少提供一个 --ref 名称=参考文件路径")
    out_p = Path(out)
    out_p.mkdir(parents=True, exist_ok=True)
    ours = ours_values(run_dir, kind=kind)

    rows: List[Dict] = []
    details: List[Dict] = []
    reference_inputs: List[Dict] = []
    for spec in refs:
        name, path = parse_ref_spec(spec)
        ref_path = Path(path).resolve()
        ref, selected_column = extract_values(
            ref_path, kind=kind, explicit_col=ref_col, return_column=True
        )
        cmp = compare_sets(ours, ref)
        reference_inputs.append({
            "name": name,
            "path": str(ref_path),
            "sha256": _sha256_file(ref_path),
            "size_bytes": int(ref_path.stat().st_size),
            "n_values_after_normalization": len(ref),
            "selected_column": selected_column,
        })
        row = {
            "reference": name, "reference_file": str(ref_path),
            "reference_sha256": _sha256_file(ref_path),
            "reference_n_values": len(ref),
            "kind": kind, "n_ours": cmp["n_ours"], "n_ref": cmp["n_ref"],
            "n_intersection": cmp["n_intersection"], "n_only_ours": cmp["n_only_ours"],
            "n_only_ref": cmp["n_only_ref"], "jaccard": cmp["jaccard"],
            "overlap_coefficient": cmp["overlap_coefficient"],
            "precision": cmp["precision"], "recall": cmp["recall"], "f1": cmp["f1"],
        }
        rows.append(row)
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name)[:40] or "ref"
        (out_p / f"仅灵素_{safe}.txt").write_text("\n".join(cmp["only_ours"]), "utf-8")
        (out_p / f"仅参考_{safe}.txt").write_text("\n".join(cmp["only_ref"]), "utf-8")
        (out_p / f"交集_{safe}.txt").write_text("\n".join(cmp["intersection"]), "utf-8")
        details.append({"name": name, **cmp})

    summary = pd.DataFrame(rows)
    summary_path = out_p / "benchmark_summary.csv"
    summary.to_csv(summary_path, index=False, encoding="utf-8-sig")

    lines = [
        "# 跨工具结果对照（Benchmark）", "",
        f"- 工具：{APP_NAME}（{APP_CN}）v{VERSION}",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- 灵素结果目录：`{Path(run_dir).resolve()}`",
        f"- 比较口径（kind）：`{kind}`；灵素集合 {len(ours)} 个",
        "",
        "> 说明：参考集默认仅作为对照集合，不自动视为金标准。Precision / Recall / F1 在此默认表示集合一致性描述；只有当参考集经独立专家或公认标准验证并被明确指定为金标准时，才可解释为预测性能指标。"
        "不同平台的数据版本、OB/DL 筛选口径、靶点预测算法与疾病靶点来源不同，差异需要逐项解释，不能简单判定谁对谁错。",
        "",
        "## 汇总", "",
        "| 参考平台 | 灵素 | 参考 | 交集 | 仅灵素 | 仅参考 | Jaccard | 重叠系数 | Precision | Recall | F1 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r['reference']} | {r['n_ours']} | {r['n_ref']} | {r['n_intersection']} | {r['n_only_ours']} | "
            f"{r['n_only_ref']} | {r['jaccard']:.4f} | {r['overlap_coefficient']:.4f} | "
            f"{r['precision']:.4f} | {r['recall']:.4f} | {r['f1']:.4f} |"
        )
    lines += ["", "## 差异清单文件", ""]
    for r in rows:
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in r["reference"])[:40] or "ref"
        lines.append(f"- **{r['reference']}**：交集（`交集_{safe}.txt`）、仅灵素（`仅灵素_{safe}.txt`）、仅参考（`仅参考_{safe}.txt`）")
    lines += [
        "", "## 结果解读提醒", "",
        "1. 先核对参考平台的数据版本与筛选阈值（如 TCMSP 年份、OB≥30 / DL≥0.18、靶点预测库版本），再解释差异；",
        "2. 用 `tables/evidence_summary.csv` 查看灵素各证据等级占比，避免把数据库关联当作实验证据；",
        "3. 默认参考集不是金标准；Precision / Recall / F1 仅为集合一致性描述，不能直接宣称为准确率或模型性能；",
        "4. 本报告只做集合层面比较，不评价平台优劣；如需逐项对照，可按成分/靶点/通路分别输出参考集后重复此命令。",
    ]
    report_path = out_p / "benchmark_report.md"
    report_path.write_text("\n".join(lines), "utf-8")

    run_path = Path(run_dir).resolve()
    table_name = {
        "shared_targets": "shared_targets.csv",
        "disease_targets": "disease_targets.csv",
        "ppi_nodes": "ppi_nodes.csv",
        "hub_genes": "hub_genes.csv",
        "compounds": "compounds.csv",
    }[kind]
    ours_path = (run_path / "tables" if (run_path / "tables").exists() else run_path) / table_name
    manifest = {
        "schema_version": "1.1",
        "tool": f"{APP_NAME} ({APP_CN})", "version": VERSION,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_dir": str(run_path), "kind": kind,
        "ours_input": {
            "path": str(ours_path.resolve()),
            "sha256": _sha256_file(ours_path),
            "n_values_after_normalization": len(ours),
        },
        "source_run": _run_context(run_path),
        "reference_role": "comparison_set_not_gold_standard",
        "metric_interpretation": (
            "Precision/recall/F1 are set-agreement descriptors by default. "
            "They are predictive-performance metrics only when the reference is independently validated as a gold standard."
        ),
        "reference_inputs": reference_inputs,
        "summary": rows,
    }
    manifest_path = out_p / "benchmark_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), "utf-8")

    return {"out": str(out_p), "summary": summary, "summary_path": str(summary_path),
            "report_path": str(report_path), "manifest_path": str(manifest_path), "details": details}
