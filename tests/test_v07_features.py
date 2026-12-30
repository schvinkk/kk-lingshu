"""v0.7 功能测试：方剂相似度热图、对接批量调度参数、处方→网络药理学联动。"""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pandas as pd

from lingshu.cli import main as cli_main
from lingshu.np import dock as dock_mod
from lingshu.rx.bridge import build_rx_np_jobs
from lingshu.viz import plots


# --------------------------------------------------------------------------- #
# 1) 方剂相似度热图
# --------------------------------------------------------------------------- #
def test_similarity_heatmap_written(tmp_path):
    import matplotlib.pyplot as plt

    m = pd.DataFrame([[1.0, 0.8, 0.2], [0.8, 1.0, 0.1], [0.2, 0.1, 1.0]],
                     index=["F1", "F2", "F3"], columns=["F1", "F2", "F3"])
    m.attrs["labels"] = ["四君子汤", "六君子汤", "温胆汤"]
    clusters = pd.DataFrame({"formula_id": ["F1", "F2", "F3"], "cluster": [1, 1, 2]})
    plots.similarity_heatmap(m, clusters, tmp_path / "07_sim")
    for ext in ("png", "pdf", "svg"):
        assert (tmp_path / f"07_sim.{ext}").exists()
    plt.close("all")


# --------------------------------------------------------------------------- #
# 2) 对接：可配置 exhaustiveness / n_poses，并支持多线程与续跑
# --------------------------------------------------------------------------- #
def test_dock_exhaustiveness_and_resume_support():
    assert "exhaustiveness = {exhaustiveness}" in dock_mod.VINA_CONFIG
    assert "num_modes = {n_poses}" in dock_mod.VINA_CONFIG
    sig = inspect.signature(dock_mod.prep_docking)
    for name in ("exhaustiveness", "n_poses", "resume", "jobs"):
        assert name in sig.parameters
    assert sig.parameters["exhaustiveness"].default == 16
    assert sig.parameters["n_poses"].default == 9
    py_runner = inspect.signature(dock_mod._run_vina_python)
    assert "resume" in py_runner.parameters and "jobs" in py_runner.parameters
    src = Path(dock_mod.__file__).read_text("utf-8")
    assert "续跑" in src and "ThreadPoolExecutor" in src


# --------------------------------------------------------------------------- #
# 3) 处方 → 网络药理学 任务选择逻辑
# --------------------------------------------------------------------------- #
def _fake_rx_run(tmp_path: Path) -> Path:
    t = tmp_path / "tables"
    t.mkdir(parents=True)
    pd.DataFrame({
        "rank": [1, 2, 3, 4, 5, 6],
        "herb": ["甘草", "茯苓", "当归", "远志", "酸枣仁", "柴胡"],
        "count": [20, 18, 15, 12, 10, 4],
        "freq": [0.67, 0.6, 0.5, 0.4, 0.33, 0.13],
    }).to_csv(t / "herb_frequency.csv", index=False)
    pd.DataFrame({
        "source": ["甘草", "茯苓", "当归", "柴胡"],
        "target": ["茯苓", "当归", "远志", "甘草"],
        "count": [12, 9, 7, 1],
        "weight": [12, 9, 7, 1],
    }).to_csv(t / "cooccurrence_edges.csv", index=False)
    pd.DataFrame({
        "community": [1, 1, 1, 2, 0],
        "herb": ["茯苓", "当归", "远志", "甘草", "柴胡"],
        "degree": [4, 3, 2, 1, 0],
    }).to_csv(t / "communities.csv", index=False)
    return tmp_path


def test_build_rx_np_jobs_selection(tmp_path):
    run = _fake_rx_run(tmp_path)
    res = build_rx_np_jobs(run, ["茯苓", "当归", "远志", "黄芪"], "失眠",
                           top_pairs=2, top_herbs=3, top_communities=2)
    jobs = res["jobs"]
    assert list(jobs.columns) == ["name", "herbs", "disease", "source"]
    herbs_sets = [frozenset(h.split("、")) for h in jobs["herbs"]]
    # 药对只保留包里有数据的：茯苓-当归(9)、当归-远志(7)
    pairs = [j for j in jobs.to_dict("records") if j["source"] == "核心药对（共现）"]
    assert len(pairs) == 2
    assert all("甘草" not in p and "柴胡" not in p for p in [x["herbs"] for x in pairs])
    # 核心药组 1 全在包内（3 味），组 2 只有甘草在包内 < min_size → 跳过
    comms = [j for j in jobs.to_dict("records") if j["source"] == "Louvain 核心药组"]
    assert len(comms) == 1 and set(comms[0]["herbs"].split("、")) == {"茯苓", "当归", "远志"}
    # 高频药 Top3 与核心药组 1 是同一组药 → 去重后只保留一条
    assert sum(1 for h in herbs_sets if h == frozenset({"茯苓", "当归", "远志"})) == 1
    assert res["matched_herbs"] == ["茯苓", "当归", "远志"]
    assert res["unmatched_herbs"] == ["甘草", "酸枣仁", "柴胡"]
    assert len(set(herbs_sets)) == len(herbs_sets)  # 无重复任务

    # 只开高频药任务时，应按频次优先取包内药材
    res2 = build_rx_np_jobs(run, ["茯苓", "当归", "远志", "黄芪"], "失眠",
                            top_pairs=0, top_herbs=3, top_communities=0)
    top = [j for j in res2["jobs"].to_dict("records") if j["source"] == "高频药物"]
    assert len(top) == 1 and top[0]["herbs"] == "茯苓、当归、远志"


def test_build_rx_np_jobs_no_overlap(tmp_path):
    run = _fake_rx_run(tmp_path)
    res = build_rx_np_jobs(run, ["黄芪", "丹参"], "失眠")
    assert res["jobs"].empty
    assert res["notes"] and "数据包" in res["notes"][0]


def test_cli_rx_to_np_spec_only(tmp_path, capsys):
    run = _fake_rx_run(tmp_path / "rx")
    out = tmp_path / "to_np"
    # 内置 demo 包只有黄芪、丹参 → 无交集（关闭 v0.15 的自动建包），退出码 2 且 jobs.csv 仍落盘（表头）
    code = cli_main(["rx", "to-np", "--rx-run", str(run), "--pack", "demo_huangqi_danshen",
                     "--disease", "失眠", "--out", str(out), "--spec-only", "--json",
                     "--no-auto-pack"])
    assert code == 2
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["n_jobs"] == 0
    assert Path(payload["jobs"]).exists()