# -*- coding: utf-8 -*-
"""AC1：60 条虚构标注句（3 类各 20 条）上规则召回率 >= 90%（pytest 报告）。

原文关键串：60 条 / 3 类各 20 条 / 召回率 / 90%。

召回的定义写清楚（工单没给公式，这里定死并公开）：
    召回率 = 被至少一条同类 flag 覆盖的 gold 标注数 / gold 标注总数
「覆盖」指 flag 的 span 区间包含 gold 子串，且 flag_type 相同。
只要 span 起点差一个字也算覆盖——因为复核人要的是「这处被标到了」。

★ 指标必须带能打破它的开关：下面 test_recall_drops_when_a_rule_is_disabled
  证明召回率真的依赖规则在工作，而不是恒等于 100%。
"""
from __future__ import annotations

import pytest

from conftest import has_gold

THRESHOLD = 0.90
EXPECT_PER_CLASS = 20
EXPECT_TOTAL = 60


def _recall(rows, det):
    segs = [{"segment_id": r["segment_id"], "text": r["text"]} for r in rows]
    flags = det(segs)
    by = {}
    for f in flags:
        by.setdefault(f["segment_id"], []).append(f)
    total = hit = 0
    missed = []
    for r in rows:
        fs = by.get(r["segment_id"], [])
        for g in r["gold"]:
            total += 1
            if has_gold(r["text"], fs, g):
                hit += 1
            else:
                missed.append((r["segment_id"], g["flag_type"], g["text"]))
    return hit, total, missed


def test_fixture_is_60_sentences_with_20_per_class(rows):
    """夹具规模：60 条，三类各 20 条。硬编码期望值，不用「>=20」糊过去。"""
    assert len(rows) == EXPECT_TOTAL
    counts = {}
    for r in rows:
        counts[r["class"]] = counts.get(r["class"], 0) + 1
    assert counts == {
        "third_party_personal": EXPECT_PER_CLASS,
        "unpublished_business": EXPECT_PER_CLASS,
        "unlicensed_brand": EXPECT_PER_CLASS,
    }, counts
    ids = [r["segment_id"] for r in rows]
    assert len(ids) == len(set(ids)), "segment_id 必须唯一"


def test_recall_at_least_90_percent(rows, det):
    """AC1 主断言：召回率 >= 90%。"""
    hit, total, missed = _recall(rows, det)
    rate = hit / total
    print("[AC1] gold=%d  hit=%d  recall=%.4f  threshold=%.2f"
          % (total, hit, rate, THRESHOLD))
    assert total == EXPECT_TOTAL
    assert rate >= THRESHOLD, "召回率 %.4f 低于 %.2f，漏检：%s" % (rate, THRESHOLD, missed[:10])


def test_recall_per_class(rows, det):
    """三类分别算召回，防止「一类 100% 另一类 60% 但合计过线」。"""
    for cls in ("third_party_personal", "unpublished_business", "unlicensed_brand"):
        sub = [r for r in rows if r["class"] == cls]
        hit, total, missed = _recall(sub, det)
        rate = hit / total
        print("[AC1] class=%-22s recall=%.4f (%d/%d)" % (cls, rate, hit, total))
        assert rate >= THRESHOLD, (cls, rate, missed[:5])


def test_recall_drops_when_a_rule_is_disabled(rows, det):
    """★ 反证：把「指标词与数字同句共现」这条规则关掉，召回率必须掉到阈值以下。

    这条是 AC1 的核心防线——若指标恒为 100% 且任何改动都不影响它，
    那这个「召回率 ≥ 90%」就等于没测。实测关掉业务规则后 40/60 = 0.6667。
    """
    segs = [{"segment_id": r["segment_id"], "text": r["text"]} for r in rows]
    # 用 project_config 把指标词表清空（等价于关掉这条规则），不碰交付树
    flags = det(segs, {"business_metric_words": ["__绝不出现的词__"]})
    by = {}
    for f in flags:
        by.setdefault(f["segment_id"], []).append(f)
    hit = total = 0
    for r in rows:
        fs = by.get(r["segment_id"], [])
        for g in r["gold"]:
            total += 1
            if has_gold(r["text"], fs, g):
                hit += 1
    rate = hit / total
    print("[AC1] 关掉业务规则后 recall=%.4f (%d/%d)" % (rate, hit, total))
    assert rate < THRESHOLD, "关掉业务规则后召回率仍有 %.4f，说明该类没有被规则覆盖" % rate


def test_every_flag_is_well_formed(rows, det):
    """每条 flag 的字段与 span 都合法：0 <= start < end <= len(text)。"""
    segs = [{"segment_id": r["segment_id"], "text": r["text"]} for r in rows]
    by_seg = {r["segment_id"]: r for r in rows}
    flags = det(segs)
    assert flags
    for f in flags:
        assert set(f) >= {"segment_id", "span_start", "span_end", "flag_type",
                          "reason", "confidence", "detector"}
        assert f["flag_type"] in ("third_party_personal", "unpublished_business",
                                  "unlicensed_brand")
        text = by_seg[f["segment_id"]]["text"]
        assert 0 <= f["span_start"] < f["span_end"] <= len(text), f
        assert f["confidence"] == 1.0, f
        assert f["detector"] == "rule", f
        assert f["reason"], f


def test_no_extra_flags_on_the_fixture(rows, det):
    """干净样本上不许多报：60 条 gold 对应 60 条 flag，多报就是误报。

    这条不放松：如果实现为了「保证召回」把每条都整段标红，召回率会是 100%，
    但 precision 崩了。用条数相等把它卡住。
    """
    segs = [{"segment_id": r["segment_id"], "text": r["text"]} for r in rows]
    flags = det(segs)
    gold = sum(len(r["gold"]) for r in rows)
    print("[AC1] flags=%d  gold=%d" % (len(flags), gold))
    assert len(flags) == gold
