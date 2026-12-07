# -*- coding: utf-8 -*-
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "pkg"))

DATA = os.path.join(HERE, "data")


@pytest.fixture(scope="session")
def rows():
    out = []
    with open(os.path.join(DATA, "sentences.jsonl"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


@pytest.fixture(scope="session")
def lexicon_path():
    return os.path.join(DATA, "lexicon.yaml")


@pytest.fixture(scope="session")
def lex(lexicon_path):
    from lexicon import Lexicon
    return Lexicon(lexicon_path)


@pytest.fixture()
def det(lex):
    """每个测试一个独立 Lexicon 实例，避免热加载状态互相干扰。"""
    import rules
    class D:
        def __call__(self, segments, cfg=None):
            return rules.detect_sensitive_rules(segments, cfg, lex)
    return D()


@pytest.fixture(scope="session")
def rows_by_seg(rows):
    return {r["segment_id"]: r for r in rows}


def covered(text, flag, gold_text):
    """该 flag 的 span 是否覆盖了 gold 子串。"""
    if flag["flag_type"] != gold_text["flag_type"]:
        return False
    span = text[flag["span_start"]:flag["span_end"]]
    return gold_text["text"] in span


def has_gold(text, flags, gold):
    return any(covered(text, f, gold) for f in flags)
