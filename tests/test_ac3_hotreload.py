# -*- coding: utf-8 -*-
"""AC3：修改 YAML 词表后不重启服务即生效（有测试）。

原文关键串：修改 YAML / 不重启 / 即生效。

做法：把 lexicon.yaml 复制到临时目录，用同一个 Lexicon 实例（= 同一个「服务」）
先后 detect 两次，中间只改文件、不重建实例。第二次结果必须跟着变。

★ 反证：同一个实例、**文件不改**、连跑两次，结果必须完全相同。
  否则「第二次变了」可能来自随机性或实例内部状态，不能归因于热加载。
★ 还要断言 reloads 计数真的增加，否则「生效」可能只是每次 detect 都重读文件
  （那样也能通过，但不是「检测到变化才重载」的语义，性能上也不成立）。
"""
from __future__ import annotations

import os
import shutil

import pytest


def _write(path, brands, authorized):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("brand_library:\n")
        for b in brands:
            f.write("  - %s\n" % b)
        f.write("\nauthorized_brands:\n")
        for b in authorized:
            f.write("  - %s\n" % b)
        f.write("\nthird_party_names:\n  - 孙六顺\n")
        f.write("\nauthorized_people:\n  - 陈示例\n")
        f.write("\nbusiness_metric_words:\n  - 营收\n")
        f.write("\nprivate_topic_hints:\n  - 他离婚\n")


def test_yaml_change_takes_effect_without_restart(tmp_path, lexicon_path):
    """改 YAML 加白一个品牌 -> 同一实例下一次 detect 就不再标它。"""
    from lexicon import Lexicon
    import rules

    p = str(tmp_path / "lexicon.yaml")
    shutil.copyfile(lexicon_path, p)
    lex = Lexicon(p)

    segs = [{"segment_id": "H01", "text": "赞助方是示例饮品。"}]
    first = rules.detect_sensitive_rules(segs, None, lex)
    assert any(f["flag_type"] == "unlicensed_brand" for f in first), "初始状态应标红"

    _write(p, ["示例饮品", "样例云"], ["示例饮品"])
    second = rules.detect_sensitive_rules(segs, None, lex)
    assert not any(f["flag_type"] == "unlicensed_brand" for f in second), \
        "改 YAML 后仍标红，说明没有热加载"


def test_reloads_counter_increases_only_on_change(tmp_path, lexicon_path):
    """reloads 只在该文件真的变化时增加（不是每次 detect 都重读）。"""
    from lexicon import Lexicon
    import rules

    p = str(tmp_path / "lexicon.yaml")
    shutil.copyfile(lexicon_path, p)
    lex = Lexicon(p)
    segs = [{"segment_id": "H02", "text": "赞助方是示例饮品。"}]

    n0 = lex.reloads
    rules.detect_sensitive_rules(segs, None, lex)
    rules.detect_sensitive_rules(segs, None, lex)
    assert lex.reloads == n0, "文件没变却重载了，说明检查逻辑失效"

    _write(p, ["示例饮品"], [])
    rules.detect_sensitive_rules(segs, None, lex)
    assert lex.reloads == n0 + 1, "文件变了却没重载"


def test_unchanged_file_gives_identical_result(tmp_path, lexicon_path):
    """★ 反证：文件不改，连跑两次结果必须逐字段相同。"""
    from lexicon import Lexicon
    import rules

    p = str(tmp_path / "lexicon.yaml")
    shutil.copyfile(lexicon_path, p)
    lex = Lexicon(p)
    segs = [{"segment_id": "H03", "text": "营收是 3800 万，赞助方是示例饮品。"}]
    a = rules.detect_sensitive_rules(segs, None, lex)
    b = rules.detect_sensitive_rules(segs, None, lex)
    assert a == b
    assert a, "该样本必须有命中，否则这条反证是空转"


def test_new_brand_added_to_library_is_detected_immediately(tmp_path, lexicon_path):
    """反向：往词库新增一个品牌（不在白名单），下一次 detect 立刻报出来。"""
    from lexicon import Lexicon
    import rules

    p = str(tmp_path / "lexicon.yaml")
    shutil.copyfile(lexicon_path, p)
    lex = Lexicon(p)
    segs = [{"segment_id": "H04", "text": "合作方是新增品牌甲。"}]
    assert rules.detect_sensitive_rules(segs, None, lex) == []

    _write(p, ["示例饮品", "新增品牌甲"], ["示例饮品"])
    out = rules.detect_sensitive_rules(segs, None, lex)
    assert len(out) == 1 and out[0]["flag_type"] == "unlicensed_brand"


def test_missing_required_key_is_reported(lexicon_path):
    """词表缺键要能查出来，不能静默当成空表继续跑。"""
    from lexicon import Lexicon, REQUIRED_KEYS
    lex = Lexicon(lexicon_path)
    assert lex.missing() == []
    assert set(REQUIRED_KEYS) <= set(lex.data)

def test_print_readings_for_acceptance_evidence(tmp_path, lexicon_path):
    """把热加载的可观测读数打出来，供 ACCEPTANCE / 交付正文逐字引用。

    ★ 打印三件事，正文可直接抄：
      ① 同一个 Lexicon 实例（= 同一个「服务」，没重启）改文件前后的标红条数；
      ② reloads 计数在「文件不变」时 +0、「文件改变」时 +1；
      ③ 两次 detect 之间没有重建实例——实例 id 相同。
    """
    from lexicon import Lexicon
    import rules

    p = str(tmp_path / "hl.yaml")
    shutil.copyfile(lexicon_path, p)
    lex = Lexicon(p)
    lex_id = id(lex)
    segs = [{"segment_id": "HP1", "text": "赞助方是示例饮品。"}]

    n0 = lex.reloads
    before = rules.detect_sensitive_rules(segs, None, lex)
    b_cnt = len([f for f in before if f["flag_type"] == "unlicensed_brand"])
    # 文件不改，再跑一次：reloads 必须不动
    rules.detect_sensitive_rules(segs, None, lex)
    n_nochange = lex.reloads - n0

    # 只改文件、不重建实例
    _write(p, ["示例饮品", "样例云"], ["示例饮品"])
    after = rules.detect_sensitive_rules(segs, None, lex)
    a_cnt = len([f for f in after if f["flag_type"] == "unlicensed_brand"])
    n_change = lex.reloads - n0

    # ★ 不打印 id(lex)：那是运行时的对象地址，每次重跑都不同。
    #   把它写进交付正文会立刻失效，而且 CLAUDE 的 A10/A15 要求正文引用行与日志
    #   逐字相同——地址漂移会让「本应逐字相同」变成必然不同。
    #   要证明「没重建实例」，判「同一个引用」即可，不必给数字。
    print("[AC3] 同一实例复用=%s 改文件前标红=%d 条 -> 改文件后标红=%d 条；"
          "文件不变 reloads+%d，文件改变 reloads+%d"
          % (id(lex) == lex_id, b_cnt, a_cnt, n_nochange, n_change))
    assert id(lex) == lex_id, "实例被重建了，那就不是热加载"
    assert b_cnt == 1 and a_cnt == 0
    assert n_nochange == 0 and n_change == 1
