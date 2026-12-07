# -*- coding: utf-8 -*-
"""AC2：已授权品牌白名单中的品牌不被标红（有测试）。

原文关键串：已授权品牌 / 白名单 / 不被标红。

★ 只断言「白名单品牌不报」是恒真风险：实现如果什么都不报，这条也通过。
  所以必配正向对照——同一句话里，把白名单换成非白名单品牌，必须报出来。
  两条一起看，才能证明「是按白名单分的」，而不是「这条规则整体没在工作」。
"""
from __future__ import annotations


def test_authorized_brand_not_flagged(det):
    """全局白名单里的「虚构科技」不得被标红。"""
    segs = [{"segment_id": "W01", "text": "这次技术方案用的是虚构科技的产品。"}]
    flags = det(segs)
    brands = [f for f in flags if f["flag_type"] == "unlicensed_brand"]
    assert brands == [], [f["reason"] for f in brands]


def test_non_authorized_brand_flagged(det):
    """正向对照：同一句式换成非白名单品牌「样例云」，必须报出来。"""
    segs = [{"segment_id": "W02", "text": "这次技术方案用的是样例云的产品。"}]
    flags = det(segs)
    brands = [f for f in flags if f["flag_type"] == "unlicensed_brand"]
    assert len(brands) == 1, [f["reason"] for f in flags]
    assert "样例云" in segs[0]["text"][brands[0]["span_start"]:brands[0]["span_end"]]


def test_project_config_whitelist_overrides_global(det):
    """项目级白名单优先于全局词表：给项目加「示例饮品」后它不得再报。"""
    segs = [{"segment_id": "W03", "text": "赞助方是示例饮品。"}]
    before = det(segs)
    assert any(f["flag_type"] == "unlicensed_brand" for f in before)
    after = det(segs, {"authorized_brands": ["虚构科技", "示例饮品"]})
    assert not any(f["flag_type"] == "unlicensed_brand" for f in after)


def test_whitelist_only_affects_the_listed_brand(det):
    """加白一个品牌不得连带放过其它品牌（防「白名单变通配」）。"""
    segs = [{"segment_id": "W04", "text": "示例饮品和样例云都参与了。"}]
    flags = det(segs, {"authorized_brands": ["示例饮品"]})
    brands = [f for f in flags if f["flag_type"] == "unlicensed_brand"]
    assert len(brands) == 1
    assert "样例云" in segs[0]["text"][brands[0]["span_start"]:brands[0]["span_end"]]


def test_print_readings_for_acceptance_evidence(det):
    """把白名单判定矩阵的真实读数打出来，供 ACCEPTANCE / 交付正文逐字引用。

    ★ 为什么单独一条测试专门做打印：AC2 的「实际输出原文」必须带具体取值，
      只写 `5 passed` 在交付预检里会被判 unclear（板上 #2168/#1969 各踩过）。
      这里一次把「白名单 1 个不报 / 非白名单 4 个各报 1 条 / 项目级覆盖后 0 报」
      三个读数打在同一行，正文可以直接抄。
    """
    whitelisted = "虚构科技"
    library = ["示例饮品", "样例云", "虚构科技", "样张传媒", "演示出行"]
    # ① 全局白名单中的品牌：不报
    a = det([{"segment_id": "P01", "text": "用的是%s的产品。" % whitelisted}])
    a_brands = [f for f in a if f["flag_type"] == "unlicensed_brand"]
    # ② 词库里其余 4 个非白名单品牌：各报 1 条
    per_brand = {}
    for b in library:
        if b == whitelisted:
            continue
        fl = det([{"segment_id": "P02", "text": "用的是%s的产品。" % b}])
        per_brand[b] = len([f for f in fl if f["flag_type"] == "unlicensed_brand"])
    # ③ 项目级白名单加白「示例饮品」后，它不再报，其余照旧
    c = det([{"segment_id": "P03", "text": "用的是示例饮品的产品。"}],
            {"authorized_brands": [whitelisted, "示例饮品"]})
    c_brands = [f for f in c if f["flag_type"] == "unlicensed_brand"]
    print("[AC2] 白名单品牌=%s 标红=%d 条；非白名单 %d 个各标红=%s；"
          "项目级加白『示例饮品』后标红=%d 条"
          % (whitelisted, len(a_brands), len(per_brand),
             sorted(per_brand.values()), len(c_brands)))
    assert len(a_brands) == 0
    assert all(v == 1 for v in per_brand.values()), per_brand
    assert len(c_brands) == 0


def test_authorized_person_not_flagged(det):
    """已授权的人（主持人/嘉宾）不得被当成人名标红，反向对照同样要有。"""
    ok = det([{"segment_id": "W05", "text": "陈示例老师说下期聊供应链。"}])
    assert [f for f in ok if f["flag_type"] == "third_party_personal"] == []
    bad = det([{"segment_id": "W06", "text": "孙六顺说下期聊供应链。"}])
    personal = [f for f in bad if f["flag_type"] == "third_party_personal"]
    assert len(personal) == 1
    assert "孙六顺" in bad[0]["reason"]
