"""处方分析核心算法测试：频次、Apriori、关联规则、聚类。"""

from __future__ import annotations

import pandas as pd
import pytest

from lingshu.rx import core as rxc


@pytest.fixture()
def sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "formula_id": ["F1", "F1", "F1", "F2", "F2", "F2", "F3", "F3", "F3", "F4", "F4"],
            "herb": ["甘草", "茯苓", "白术", "甘草", "茯苓", "桂枝", "甘草", "桂枝", "白芍", "甘草", "白芍"],
        }
    )


def test_transactions(sample_df):
    trans = rxc.transactions(sample_df)
    assert len(trans) == 4
    assert {"甘草", "茯苓", "白术"} in trans


def test_herb_frequency(sample_df):
    f = rxc.herb_frequency(sample_df)
    assert f.iloc[0]["herb"] == "甘草"
    assert f.iloc[0]["count"] == 4
    assert f.iloc[0]["freq"] == pytest.approx(1.0)
    assert f["count"].is_monotonic_decreasing


def test_apriori_counts(sample_df):
    trans = rxc.transactions(sample_df)
    freq = rxc.apriori(trans, min_support=0.5, max_len=3)
    pairs = freq[2]
    # 甘草+茯苓 出现 2/4 = 0.5，甘草+桂枝、甘草+白芍、甘草+白术 也是 0.5
    items = set(pairs["items"])
    assert "甘草+茯苓" in items or "茯苓+甘草" in items
    row = pairs[pairs["items"].str.contains("茯苓")].iloc[0]
    assert row["count"] == 2
    assert row["support"] == pytest.approx(0.5)


def test_apriori_empty_when_threshold_too_high(sample_df):
    trans = rxc.transactions(sample_df)
    freq = rxc.apriori(trans, min_support=0.99, max_len=2)
    # 只有甘草达到 1.0
    assert freq[1].shape[0] == 1
    assert 2 not in freq


def test_association_rules_metrics(sample_df):
    rules = rxc.association_rules(sample_df, min_support=0.25, min_confidence=0.1, min_lift=0.0)
    assert not rules.empty
    # confidence = support(A∪B)/support(A)，lift = conf/support(B)
    r = rules[(rules["antecedent"] == "甘草") & (rules["consequent"] == "茯苓")].iloc[0]
    assert r["support"] == pytest.approx(0.5)
    assert r["confidence"] == pytest.approx(0.5)
    assert r["lift"] == pytest.approx(0.5 / 0.5)


def test_cooccurrence_min_count(sample_df):
    edges, G = rxc.cooccurrence(sample_df, min_count=2)
    assert not edges.empty
    assert edges["weight"].min() >= 2
    assert G.number_of_nodes() >= 2


def test_cluster_herbs(sample_df):
    Z, herbs = rxc.cluster_herbs(sample_df, top=10)
    assert Z.shape[0] == len(herbs) - 1
    assert "甘草" in herbs


def test_load_formulas_long_and_wide(tmp_path):
    long_csv = tmp_path / "long.csv"
    long_csv.write_text("formula_id,herb\nF1,甘草\nF1,茯苓\n", "utf-8")
    df = rxc.load_formulas(long_csv)
    assert set(df.columns) >= {"formula_id", "herb"}
    assert len(df) == 2

    wide_csv = tmp_path / "wide.csv"
    wide_csv.write_text("方名,药1,药2,药3\n四君子汤,人参,白术,\n四物汤,当归,川芎,白芍\n", "utf-8")
    df2 = rxc.load_formulas(wide_csv)
    assert df2["formula_id"].nunique() == 2
    assert set(df2["herb"]) == {"人参", "白术", "当归", "川芎", "白芍"}
