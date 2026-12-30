"""v0.19.7：成分可信度复核标记（初级代谢物/溶剂/跨药材错配）与 --drop-review 口径。"""
import pandas as pd

from lingshu.np.core import screen_compounds


def _df():
    return pd.DataFrame(
        {
            "compound_id": ["C1", "C2", "C3", "C4", "C5"],
            "name": ["Tanshinone Iia", "Alanine", "Chloramphenicol", "Baicalin", "Baicalin"],
            "herb_cn": ["丹参", "丹参", "三七", "丹参", "黄芩"],
            "ob": [49.9, 87.7, 67.2, 40.1, 40.1],
            "dl": [0.4, 0.3, 0.3, 0.7, 0.7],
            "n_targets": [35, 1, 101, 86, 86],
        }
    )


def test_flag_review_marks_trivial_and_mismatch():
    out = screen_compounds(_df(), ob_cutoff=30, dl_cutoff=0.18, keep_missing=True)
    flags = dict(zip(out["name"], out["review_flag"]))
    assert flags["Tanshinone Iia"] is False
    assert flags["Alanine"] is True
    assert flags["Chloramphenicol"] is True


def test_cross_herb_rule_respects_expected_herb():
    """黄芩苷记在黄芩名下不算错配，记在丹参名下要标记。"""
    out = screen_compounds(_df(), ob_cutoff=30, dl_cutoff=0.18, keep_missing=True)
    sub = out[out["name"] == "Baicalin"].set_index("herb_cn")
    assert bool(sub.loc["丹参", "review_flag"]) is True
    assert bool(sub.loc["黄芩", "review_flag"]) is False


def test_review_reason_is_readable():
    out = screen_compounds(_df(), ob_cutoff=30, dl_cutoff=0.18, keep_missing=True)
    reason = out.loc[out["name"] == "Alanine", "review_reason"].iloc[0]
    assert "初级代谢物" in reason


def test_no_false_positive_on_substring():
    """2-Phenylethanol 不应被 'ethanol' 规则误伤。"""
    df = pd.DataFrame(
        {"compound_id": ["X"], "name": ["2-Phenylethanol"], "herb_cn": ["丹参"], "ob": [60.0], "dl": [0.3]}
    )
    out = screen_compounds(df, ob_cutoff=30, dl_cutoff=0.18, keep_missing=True)
    assert bool(out["review_flag"].iloc[0]) is False
