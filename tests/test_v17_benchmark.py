"""v0.17：跨工具结果对照（np benchmark）测试，不联网。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from lingshu import benchmark as bm
from lingshu.cli import main as cli_main


def _fake_np_run(tmp_path: Path) -> Path:
    run = tmp_path / "np"
    t = run / "tables"
    t.mkdir(parents=True)
    pd.DataFrame({"gene": ["IL6", "TNF", "TP53", "MYC"], "n_compounds": [5, 4, 3, 2]}).to_csv(
        t / "shared_targets.csv", index=False)
    pd.DataFrame({"gene": ["IL6", "TNF", "STAT3"], "score": [1, 2, 3]}).to_csv(
        t / "disease_targets.csv", index=False)
    pd.DataFrame({"gene": ["IL6", "TNF"], "mcc": [9, 8]}).to_csv(t / "hub_genes.csv", index=False)
    pd.DataFrame({"compound_id": ["C1", "C2"], "name": ["Quercetin", "Kaempferol"]}).to_csv(
        t / "compounds.csv", index=False)
    return run


def test_compare_sets_metrics():
    c = bm.compare_sets(["IL6", "TNF", "TP53", "MYC"], ["IL6", "TNF", "STAT3"])
    assert c["n_ours"] == 4 and c["n_ref"] == 3 and c["n_intersection"] == 2
    assert c["n_only_ours"] == 2 and c["n_only_ref"] == 1
    assert c["precision"] == 0.5 and round(c["recall"], 4) == 0.6667
    assert c["jaccard"] == round(2 / 5, 4)
    assert c["overlap_coefficient"] == round(2 / 3, 4)
    assert c["only_ours"] == ["MYC", "TP53"] and c["only_ref"] == ["STAT3"]
    # 空集不除零
    e = bm.compare_sets([], [])
    assert e["jaccard"] == 0 and e["precision"] == 0 and e["f1"] == 0


def test_extract_values_and_auto_columns(tmp_path: Path):
    p = tmp_path / "ref.csv"
    pd.DataFrame({"Gene.symbol": ["il6", "TNF", " ", "STAT3"], "other": [1, 2, 3, 4]}).to_csv(p, index=False)
    vals = bm.extract_values(p, kind="shared_targets")
    assert vals == ["IL6", "TNF", "STAT3"]
    # txt 单列基因列表
    t = tmp_path / "genes.txt"
    t.write_text("Gene\nIL6\nTP53\nMYC\n", "utf-8")
    assert bm.extract_values(t, kind="shared_targets") == ["IL6", "TP53", "MYC"]
    # 化合物按大小写不敏感
    c = tmp_path / "comps.csv"
    pd.DataFrame({"compound_name": ["Quercetin", "kaempferol"]}).to_csv(c, index=False)
    assert bm.extract_values(c, kind="compounds") == ["quercetin", "kaempferol"]
    # 显式列名
    x = tmp_path / "explicit.csv"
    pd.DataFrame({"mycol": ["A", "B"]}).to_csv(x, index=False)
    assert bm.extract_values(x, kind="shared_targets", explicit_col="mycol") == ["A", "B"]


def test_run_benchmark_multiple_refs(tmp_path: Path):
    run = _fake_np_run(tmp_path)
    r1 = tmp_path / "ref1.csv"
    pd.DataFrame({"gene": ["IL6", "TNF", "STAT3"]}).to_csv(r1, index=False)
    r2 = tmp_path / "ref2.xlsx"
    pd.DataFrame({"Target": ["il6", "MYC", "EGFR"]}).to_excel(r2, index=False)
    out = tmp_path / "bench"
    res = bm.run_benchmark(run, [f"平台A={r1}", f"平台B={r2}"], out, kind="shared_targets")
    assert Path(res["summary_path"]).exists() and Path(res["report_path"]).exists()
    assert Path(res["manifest_path"]).exists()
    manifest = json.loads(Path(res["manifest_path"]).read_text("utf-8"))
    import hashlib
    assert manifest["schema_version"] == "1.1"
    assert manifest["reference_role"] == "comparison_set_not_gold_standard"
    assert manifest["ours_input"]["sha256"] == hashlib.sha256(
        (run / "tables" / "shared_targets.csv").read_bytes()
    ).hexdigest()
    assert manifest["reference_inputs"][0]["sha256"] == hashlib.sha256(r1.read_bytes()).hexdigest()
    assert manifest["reference_inputs"][0]["n_values_after_normalization"] == 3
    assert manifest["reference_inputs"][0]["selected_column"] == "gene"
    assert manifest["metric_interpretation"].startswith("Precision/recall/F1")
    s = pd.read_csv(res["summary_path"])
    assert list(s["reference"]) == ["平台A", "平台B"]
    a = s.iloc[0]
    assert int(a["n_intersection"]) == 2 and int(a["n_ref"]) == 3 and abs(float(a["jaccard"]) - 0.4) < 1e-6
    b = s.iloc[1]
    assert int(b["n_intersection"]) == 2 and int(b["n_ref"]) == 3  # IL6, MYC
    report = Path(res["report_path"]).read_text("utf-8")
    assert "跨工具结果对照" in report and "平台A" in report and "不能简单判定谁对谁错" in report
    assert (out / "仅灵素_平台A.txt").read_text("utf-8").splitlines() == ["MYC", "TP53"]
    assert "STAT3" in (out / "仅参考_平台A.txt").read_text("utf-8")
    assert (out / "交集_平台A.txt").read_text("utf-8").splitlines() == ["IL6", "TNF"]
    # 其他口径
    res_h = bm.run_benchmark(run, [f"平台A={r1}"], tmp_path / "bench_hub", kind="hub_genes")
    assert int(res_h["summary"].iloc[0]["n_intersection"]) == 2
    # compounds 口径
    comp_ref = tmp_path / "cref.csv"
    pd.DataFrame({"name": ["quercetin", "curcumin"]}).to_csv(comp_ref, index=False)
    res_c = bm.run_benchmark(run, [f"C={comp_ref}"], tmp_path / "bench_c", kind="compounds")
    assert int(res_c["summary"].iloc[0]["n_intersection"]) == 1


def test_cli_benchmark_json(tmp_path, capsys):
    run = _fake_np_run(tmp_path)
    ref = tmp_path / "ref.csv"
    pd.DataFrame({"gene": ["IL6", "TNF", "STAT3"]}).to_csv(ref, index=False)
    out = tmp_path / "cli_bench"
    code = cli_main(["np", "benchmark", "--run", str(run), "--ref", f"A={ref}",
                     "--kind", "shared_targets", "--out", str(out), "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["summary"][0]["reference"] == "A"
    assert payload["summary"][0]["n_intersection"] == 2
    assert Path(payload["report_path"]).exists()