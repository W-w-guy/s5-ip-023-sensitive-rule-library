# -*- coding: utf-8 -*-
"""故障注入器 —— 反向判据：证明「正向判据真的有判别力」。

与 tools/mutate.py 的分工（两者不可互相替代）：
  mutate 改 **引擎代码**（pkg/engine.py / pkg/rules.py / pkg/lexicon.py），
         回答「规则被改坏时测试会不会红」；
  inject 改 **交付物本身**（data/lexicon.yaml / data/sentences.jsonl /
         docs/RECALL_REPORT.md），回答「交付的文件被改坏 / 被删时校验链会不会红」。

为什么必须有 inject：交付物是买家真正拿去用的东西。只做 mutate 会漏掉
「文件缺了」「数据被篡改」「报告数字对不上」这一整类缺陷——那些改动不碰代码，
mutate 一条也测不到。

三条铁律：
  1) 注入后必须先断言「文件内容真的变了」——锚点没命中报 INVALID，
     既不算抓到也不算没抓到；
  2) 注入只在临时副本里做，交付树只读；跑完比对交付树 sha256 前后一致；
  3) **不要先重跑 gen**：本包 inject 的目标就是 gen 的产物，
     先跑 gen 会把注入覆盖掉，于是每一处都 MISSED（#2809 实测踩过）。

用法：
    python tools/inject.py            # 跑全部
    python tools/inject.py --only I03 # 只跑某一条
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache",
                                ".hypothesis", ".verify.lock", "dist", ".git")

# 每条：(编号, 说明, 相对路径, 原文, 替换为)
INJECT = [
    ("I01", "词表里删掉一个品牌（60 条里对应那句应当漏检，召回率必须下降）",
     "data/lexicon.yaml", "  - 示例饮品\n", ""),

    ("I02", "词表把已授权品牌改成空（白名单失效，白名单品牌必须被标红）",
     "data/lexicon.yaml", "authorized_brands:\n  - 虚构科技\n", "authorized_brands: []\n"),

    ("I03", "词表删掉全部私事提示词（该类 20 条里 10 条应当漏检）",
     "data/lexicon.yaml", "private_topic_hints:\n", "private_topic_hints_disabled:\n"),

    ("I04", "标注句里把某条的 gold 类型改错（召回按类型严格判定，必须算漏检）",
     "data/sentences.jsonl",
     '"flag_type": "unpublished_business", "text": "营收"',
     '"flag_type": "unlicensed_brand", "text": "营收"'),

    ("I05", "标注句删掉一条（总数变 59，规模断言必须红）",
     "data/sentences.jsonl", "__DELETE_LAST_LINE__", ""),

    ("I06", "召回率报告把总体召回改成 0.9500（与现场重算不符，必须红）",
     "docs/RECALL_REPORT.md", "| 召回率 | **1.0000** |", "| 召回率 | **0.9500** |"),

    ("I07", "召回率报告删掉逐类分解表（只留总体数字，必须有断言拦住）",
     "docs/RECALL_REPORT.md", "## 2) 逐类召回", "## 2) （段落被删）"),

    ("I08", "召回率报告把 gold 总数改成 80（规模不再等于 60）",
     "docs/RECALL_REPORT.md", "| gold 标注总数 | 60 |", "| gold 标注总数 | 80 |"),

    ("I09", "删掉 README 的「怎么维护词表」一节（工单点名的交付物内容缺失）",
     "README.md", "## 怎么维护词表", "## （本节被删）"),

    ("I10", "把手机号的保留测试段位换成真实号段形态（PII 扫描必须红）",
     "data/sentences.jsonl", "13000000000", "13812345678"),
]

# 字节级注入：文本替换表达不了的那一类（换行 CRLF 是最典型的一种，
# csv/open 的 newline 处理会把它归一，文本层注入不进去）。
BIN_INJECT = [
    ("I11", "把 data/lexicon.yaml 的换行改成 CRLF（跨平台校验和必须红）",
     "data/lexicon.yaml"),
    ("I12", "删掉 docs/RECALL_REPORT.md（工单点名的交付物缺失）",
     "docs/RECALL_REPORT.md"),
]


def _sha_tree(root):
    out = {}
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in ("__pycache__", ".git", ".pytest_cache", "dist")]
        for f in files:
            if f.endswith(".pyc"):
                continue
            p = os.path.join(dirpath, f)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            out[rel] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return out


def _run_checks(root):
    """跑 verify 的轻量档：只验数据/交付物一致性，不跑变异（否则每轮几十秒）。"""
    r = subprocess.run([sys.executable, "-u", "verify.py", "--fast"],
                       cwd=root, env=ENV, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120,
                       creationflags=NO_WINDOW)
    lines = [l for l in (r.stdout or "").splitlines() if l.startswith("[FAIL]")]
    tail = [l for l in (r.stdout or "").splitlines() if l.startswith("SUMMARY")]
    return r.returncode, (tail[-1] if tail else ""), lines[:2]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    a = ap.parse_args(argv)

    print("=" * 74)
    print("关于本输出的读法：下面每一行 [CAUGHT] 都是【故意把交付物改坏后，")
    print("校验链正确地变红了】——这是它应该有的样子，不是交付件坏了。")
    print("要看的只有 MISSED（判据没咬住）与 INVALID（锚点失效）。")
    print("=" * 74)

    before = _sha_tree(HERE)
    tmp = tempfile.mkdtemp(prefix="sc2335_inj_")
    caught = missed = invalid = 0
    try:
        base_root = os.path.join(tmp, "base")
        shutil.copytree(HERE, base_root, ignore=IGNORE)
        rc, tail, fails = _run_checks(base_root)
        print("[%s] 原件必须全绿 rc=%d %s"
              % (" OK " if rc == 0 else "FAIL", rc, tail))
        if rc != 0:
            print("INJECT FAIL：原件本身不绿，反向判据无从建立")
            print("\n".join(fails))
            return 1

        todo = [x for x in INJECT if not a.only or x[0] == a.only]
        for iid, desc, rel, old, new in todo:
            d2 = tempfile.mkdtemp(prefix="sc2335_inj1_", dir=tmp)
            cand = os.path.join(d2, "c")
            shutil.copytree(HERE, cand, ignore=IGNORE)
            fp = os.path.join(cand, rel.replace("/", os.sep))

            if old == "__DELETE_LAST_LINE__":
                lines = open(fp, encoding="utf-8").read().rstrip("\n").split("\n")
                if len(lines) < 2:
                    print("[INVALID] %s %s -> 文件行数不足，无法删最后一行" % (iid, desc))
                    invalid += 1
                    continue
                b0 = open(fp, "rb").read()
                with open(fp, "w", encoding="utf-8", newline="\n") as f:
                    f.write("\n".join(lines[:-1]) + "\n")
                if open(fp, "rb").read() == b0:
                    print("[INVALID] %s %s -> 删行后内容未变" % (iid, desc))
                    invalid += 1
                    continue
            else:
                src = open(fp, encoding="utf-8").read()
                if old not in src:
                    print("[INVALID] %s %s -> 锚点没命中，注入本身失效（不是判据失效）"
                          % (iid, desc))
                    invalid += 1
                    continue
                patched = src.replace(old, new, 1)
                if patched == src:
                    print("[INVALID] %s %s -> 替换后内容未变" % (iid, desc))
                    invalid += 1
                    continue
                with open(fp, "w", encoding="utf-8", newline="\n") as f:
                    f.write(patched)

            rc2, tail2, fails2 = _run_checks(cand)
            if rc2 == 0:
                print("[MISSED] %s %s -> 校验链仍然全绿，该判据对这类缺陷无判别力"
                      % (iid, desc))
                missed += 1
            else:
                print("[CAUGHT] %s %s -> 测试正确地变红了 %s" % (iid, desc, tail2))
                if fails2:
                    print("         变红的那条：%s" % fails2[0][:110])
                caught += 1

        # ---- 字节级注入 ----
        for iid, desc, rel in (BIN_INJECT if not a.only else
                               [x for x in BIN_INJECT if x[0] == a.only]):
            d2 = tempfile.mkdtemp(prefix="sc2335_inj1_", dir=tmp)
            cand = os.path.join(d2, "c")
            shutil.copytree(HERE, cand, ignore=IGNORE)
            fp = os.path.join(cand, rel.replace("/", os.sep))
            if not os.path.isfile(fp):
                print("[INVALID] %s %s -> 目标文件不存在" % (iid, desc))
                invalid += 1
                continue
            if iid == "I12":                      # 删文件
                os.remove(fp)
                if os.path.exists(fp):
                    print("[INVALID] %s -> 文件仍存在" % iid)
                    invalid += 1
                    continue
            else:                                 # 改 CRLF
                b0 = open(fp, "rb").read()
                b1 = b0.replace(b"\n", b"\r\n")
                if b1 == b0:
                    print("[INVALID] %s %s -> 文件里没有 LF 可替换" % (iid, desc))
                    invalid += 1
                    continue
                open(fp, "wb").write(b1)
                if open(fp, "rb").read() == b0:
                    print("[INVALID] %s -> 写入后内容未变" % iid)
                    invalid += 1
                    continue
            rc2, tail2, fails2 = _run_checks(cand)
            if rc2 == 0:
                print("[MISSED] %s %s -> 校验链仍然全绿" % (iid, desc))
                missed += 1
            else:
                print("[CAUGHT] %s %s -> 测试正确地变红了 %s" % (iid, desc, tail2))
                if fails2:
                    print("         变红的那条：%s" % fails2[0][:110])
                caught += 1

        total = len([x for x in INJECT if not a.only or x[0] == a.only]) + \
            len([x for x in BIN_INJECT if not a.only or x[0] == a.only])
    finally:
        _purge(tmp)

    after = _sha_tree(HERE)
    drift = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    print("交付树只读校验：%s"
          % ("OK 未改动" if not drift else "FAIL 被改动 %s" % drift))
    ok = (missed == 0 and invalid == 0 and not drift)
    print("INJECT %s（抓到 %d/%d，未抓 %d，注入失效 %d）"
          % ("PASS" if ok else "FAIL", caught, total, missed, invalid))
    return 0 if ok else 1


def _purge(path):
    if not os.path.isdir(path):
        return
    for dirpath, dirnames, filenames in os.walk(path, topdown=False):
        for f in filenames:
            try:
                os.chmod(os.path.join(dirpath, f), 0o666)
                os.remove(os.path.join(dirpath, f))
            except OSError:
                pass
        for d in dirnames:
            try:
                os.rmdir(os.path.join(dirpath, d))
            except OSError:
                pass
    try:
        os.rmdir(path)
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main())
