# -*- coding: utf-8 -*-
"""一键复跑：三条 AC 分项 -> 全量 -> 契约 -> 数据一致 -> PII -> 变异 -> 闸门。

用法：
    python verify.py            # 全量（含变异与闸门自测）
    python verify.py --fast     # 跳过变异与闸门自测
    python verify.py --strict   # 缺任何依赖即判 FAIL（交付方自验用）

退出码 0 表示全过。

★ 数测试总数不用 `-q` + 正则取 `N passed`：包内 pytest.ini 若含 addopts，
  再传 -q 就是双重静默，输出全是进度点，汇总行可以缺失。统一 `-v` 并显式
  清空 addopts，然后数 `PASSED` 行。
★ 分项之和必须等于全量：漏跑一个测试文件会立刻暴露。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PASS = FAIL = SKIP = 0
FAILED = []
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

BASE = [sys.executable, "-m", "pytest", "-v", "--no-header",
        "-p", "no:cacheprovider", "-o", "addopts="]

AC_FILES = [
    ("AC1", "tests/test_ac1_recall.py",
     "60 条虚构标注句（3 类各 20 条）上规则召回率 >= 90%"),
    ("AC2", "tests/test_ac2_whitelist.py",
     "已授权品牌白名单中的品牌不被标红"),
    ("AC3", "tests/test_ac3_hotreload.py",
     "修改 YAML 词表后不重启服务即生效"),
]

STRICT = "--strict" in sys.argv
FAST = "--fast" in sys.argv


def rec(ok, name, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("[PASS] %s%s" % (name, ("  " + detail) if detail else ""))
    else:
        FAIL += 1
        FAILED.append(name)
        print("[FAIL] %s%s" % (name, ("  " + detail) if detail else ""))


def skip(name, why):
    global SKIP
    if STRICT:
        return rec(False, name, "SKIP 但 --strict 要求必须真跑：" + why)
    SKIP += 1
    print("[SKIP] %s  %s" % (name, why))


def run(args, timeout=600):
    return subprocess.run(args, cwd=HERE, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=NO_WINDOW)


def n_passed(out):
    return len(re.findall(r"\bPASSED\b", out))


def main():
    total_ac = 0
    print("=" * 74)
    print("分项：逐条 AC 跑对应测试文件")
    print("=" * 74)
    for ac, path, title in AC_FILES:
        r = run(BASE + ["-s", path])
        n = n_passed(r.stdout)
        total_ac += n
        ok = r.returncode == 0 and n > 0
        rec(ok, "%s 单元测试  %d passed (%s)" % (ac, n, path),
            "" if ok else "rc=%d 输出尾部：%s" % (r.returncode, r.stdout[-400:]))
        print("      AC 原文：%s" % title)
        # 注意：pytest -s 会把 print 输出拼在用例节点名后面（同一行），
        # 所以不能用 startswith 过滤，要用「包含」再截取。
        for line in r.stdout.splitlines():
            if "[AC1]" in line or "[AC2]" in line or "[AC3]" in line:
                print("      " + line[line.index("[AC"):])

    print("=" * 74)
    print("全量：pytest tests/")
    print("=" * 74)
    r = run(BASE + ["tests"])
    n_all = n_passed(r.stdout)
    rec(r.returncode == 0 and n_all > 0,
        "全量单元测试  %d passed" % n_all,
        "" if r.returncode == 0 else r.stdout[-800:])

    print("=" * 74)
    print("契约：三类定义边界、同句共现、纯函数、逐类格式规则")
    print("=" * 74)
    r = run(BASE + ["tests/test_contract.py"])
    n_contract = n_passed(r.stdout)
    total_ac += n_contract
    rec(r.returncode == 0 and n_contract > 0,
        "契约  %d passed (tests/test_contract.py)" % n_contract,
        "" if r.returncode == 0 else r.stdout[-600:])

    print("=" * 74)
    print("数据：夹具生成器幂等")
    print("=" * 74)
    r = run([sys.executable, os.path.join(HERE, "tools", "gen_sentences.py"), "--check"])
    rec(r.returncode == 0, "sentences.jsonl 与生成器字面量一致",
        (r.stdout or "").strip()[:160])

    print("=" * 74)
    print("交付物：工单【交付物】逐项存在 + 召回率报告与实算一致")
    print("=" * 74)
    # 工单【交付物】那一行必须拆成 checklist 逐项断言。
    # #2597 / #2809 都吃过「测试全绿但交付物缺失」的亏：注入删掉文档时 verify 仍全绿。
    DELIVERABLES = [
        ("pkg/rules.py", "规则检测模块 detect_sensitive_rules"),
        ("pkg/engine.py", "规则与格式实现"),
        ("data/lexicon.yaml", "YAML 词表示例"),
        ("data/sentences.jsonl", "60 条虚构标注句"),
        ("docs/RECALL_REPORT.md", "召回率报告"),
        ("README.md", "README（含维护词表一节）"),
    ]
    miss = [(p2, why) for p2, why in DELIVERABLES
            if not os.path.isfile(os.path.join(HERE, p2))
            or os.path.getsize(os.path.join(HERE, p2)) < 200]
    rec(not miss, "工单交付物逐项存在且非空（%d 项）" % len(DELIVERABLES),
        "缺失或过小：%s" % miss if miss else
        "；".join("%s=%dB" % (p2, os.path.getsize(os.path.join(HERE, p2)))
                 for p2, _ in DELIVERABLES[:3]) + " …")

    # README 是工单点名的交付物之一，且点明「如何维护词表」。
    # 只断言文件存在不够：把那一节删掉，文件照样在、照样 > 200 字节。
    # 所以逐节断言标题存在，并检查该节下面确实有内容（不是空标题）。
    rd = os.path.join(HERE, "README.md")
    rdt = open(rd, encoding="utf-8").read() if os.path.isfile(rd) else ""
    sec_ok = False
    sec_detail = "README 缺失"
    if rdt:
        m = re.search(r"^## .*维护词表.*$", rdt, re.M)
        if not m:
            sec_detail = "找不到「维护词表」小节标题"
        else:
            rest = rdt[m.end():]
            nxt = re.search(r"^## ", rest, re.M)
            body = rest[:nxt.start()] if nxt else rest
            nline = len([x for x in body.splitlines() if x.strip()])
            sec_ok = nline >= 3
            sec_detail = "该节标题存在，正文 %d 行" % nline
    rec(sec_ok, "README 含「维护词表」一节且节内有内容（工单点名的交付物）",
        sec_detail)

    # 召回率报告里的数字必须能被现场重算出来 —— 否则报告就是手写的假证据。
    #
    # ★ 2026-12-07 改（#2335 的 I06/I07/I08 三处注入全 MISSED 才发现的）：
    #   原写法是「先跑 gen_recall_report.py 再读文件」，而那个脚本会**重写**
    #   docs/RECALL_REPORT.md —— 等于注入被自己的生成步骤撤销，报告永远是对的，
    #   于是「报告数字被改坏」这类缺陷永远抓不到（看着像判据弱，实际是注入没生效）。
    #   正确做法：① 先读**盘上现有**的报告并解析数字；② 再跑一次生成器做幂等校验；
    #   ③ 比较「盘上的数字」是否等于「现场算出来的数字」。
    rep = os.path.join(HERE, "docs", "RECALL_REPORT.md")
    txt = open(rep, encoding="utf-8").read() if os.path.isfile(rep) else ""

    def _num(pat, t):
        m = re.search(pat, t)
        return m.group(1) if m else None

    on_disk = {
        "total": _num(r"\| gold 标注总数 \| (\d+) \|", txt),
        "hit": _num(r"\| 命中数 \| (\d+) \|", txt),
        "rate": _num(r"\| 召回率 \| \*\*(\d+\.\d+)\*\* \|", txt),
        "classes": ("ok" if "逐类召回" in txt else None),
    }
    r = run([sys.executable, os.path.join(HERE, "tools", "gen_recall_report.py")])
    after = open(rep, encoding="utf-8").read() if os.path.isfile(rep) else ""
    recomputed = {
        "total": _num(r"\| gold 标注总数 \| (\d+) \|", after),
        "hit": _num(r"\| 命中数 \| (\d+) \|", after),
        "rate": _num(r"\| 召回率 \| \*\*(\d+\.\d+)\*\* \|", after),
    }
    same = all(on_disk[k] == recomputed[k] for k in ("total", "hit", "rate"))
    ok_rep = (r.returncode == 0 and same and on_disk["total"] == "60"
              and on_disk["classes"] is not None)
    rec(bool(ok_rep), "召回率报告盘上数字 == 现场重算（规模 60 条）",
        "盘上 total=%s hit=%s recall=%s / 重算 total=%s hit=%s recall=%s / 一致=%s"
        % (on_disk["total"], on_disk["hit"], on_disk["rate"],
           recomputed["total"], recomputed["hit"], recomputed["rate"], same))
    # 报告必须含逐类分解与消融反证，只给一个总体数字没有说服力
    need = ["逐类召回", "消融反证", "third_party_personal", "unpublished_business",
            "unlicensed_brand"]
    hitneed = [k for k in need if k in txt]
    rec(len(hitneed) == len(need), "召回率报告含逐类分解与消融反证",
        "命中 %d/%d：%s" % (len(hitneed), len(need), hitneed))

    print("=" * 74)
    print("跨平台：被校验和覆盖的文本文件必须纯 LF（不得含 CR）")
    print("=" * 74)
    # ★ 2026-12-08 加（#2335 的注入 I11「把 lexicon.yaml 改成 CRLF」MISSED 才发现的）：
    #   原 verify 完全不看换行，于是本机把 yaml 改成 CRLF 依然全绿，而买家在 Linux
    #   clone 后 sha256sum -c 必报 FAILED（#2584 5 条、#2333 4 条都踩过）。
    #   csv.writer 默认 lineterminator='\r\n' 也会造成同样的结果，open(newline='')
    #   只是不让 open 再翻译一次，拦不住它。这条是本机唯一能提前发现的入口。
    TEXT_EXT = {".py", ".md", ".json", ".jsonl", ".yaml", ".yml", ".csv",
                ".txt", ".ini", ".cfg", ".toml", ".html", ".js", ".css", ".sh"}
    # ★ 排除清单必须与打包用同一份（tools/packlib.py）。自己再写一份前缀表会漂移：
    #   第一版我漏了 "_recv"，于是本地一个 _recv8902.py（CRLF 临时件）把这条判据判红 ——
    #   判据没错，是我的排除清单和打包清单不一致。单一来源原则。
    sys.path.insert(0, os.path.join(HERE, "tools"))
    import packlib as _P
    _skip_dir = tuple(_P.SKIP_DIRS) + ("dist", "report")
    _skip_pref = tuple(_P.SKIP_PREFIX)
    cr = []
    for dp, dns, fns in os.walk(HERE):
        dns[:] = [d for d in dns if d not in _skip_dir and not d.startswith(_skip_pref)]
        for f in fns:
            if os.path.splitext(f)[1].lower() not in TEXT_EXT:
                continue
            fp = os.path.join(dp, f)
            if b"\r\n" in open(fp, "rb").read():
                cr.append(os.path.relpath(fp, HERE).replace(os.sep, "/"))
    rec(not cr, "被校验和覆盖的文本文件全部纯 LF",
        "含 CR 的文件：%s" % (sorted(cr)[:6] if cr else "无"))

    print("=" * 74)
    print("PII：检测器自测 + 全树扫描")
    print("=" * 74)
    r = run([sys.executable, os.path.join(HERE, "tools", "selftest_pii.py")])
    rec(r.returncode == 0, "PII 检测器自测",
        (r.stdout or "").strip().splitlines()[-1] if r.stdout else "")
    r = run([sys.executable, os.path.join(HERE, "tools", "pii_scan.py")])
    rec(r.returncode == 0 and "hits=0" in (r.stdout or ""), "全树 PII 扫描 hits=0",
        (r.stdout or "").strip().splitlines()[-1] if r.stdout else "")

    if FAST:
        skip("变异测试", "--fast")
        skip("打包闸门自测", "--fast")
    else:
        print("=" * 74)
        print("变异：改坏每处规则，断言必须变红")
        print("=" * 74)
        r = run([sys.executable, os.path.join(HERE, "tools", "mutate.py")], timeout=900)
        out = r.stdout or ""
        print(out[-3000:])
        m = re.search(r"MUTATION (PASS|FAIL).*", out)
        rec(r.returncode == 0 and "MISSED 0" in out and "INVALID 0" in out,
            "变异测试  " + (m.group(0) if m else "无汇总行"))

        print("=" * 74)
        print("闸门：变异残留物不得被打进包")
        print("=" * 74)
        r = run([sys.executable, os.path.join(HERE, "tools", "make_zip.py"), "--check"])
        rec(r.returncode == 0, "打包闸门：源树无变异残留", (r.stdout or "").strip()[-200:])
        r = run([sys.executable, os.path.join(HERE, "tools", "selftest_gate.py")], timeout=600)
        rec(r.returncode == 0, "打包闸门自测（注入残留必须被拒 + 闸门失效时确实放行）",
            (r.stdout or "").strip().splitlines()[-1] if r.stdout else "")

    print("=" * 74)
    print("自洽：分项之和 == 全量（防漏跑测试文件）")
    print("=" * 74)
    rec(total_ac == n_all, "分项之和 == 全量  %d == %d" % (total_ac, n_all),
        "" if total_ac == n_all else "有测试文件没被分项覆盖，或重复计数")

    if PASS + SKIP != 0:
        print("=" * 74)
        print("SUMMARY %d/%d PASS | SKIP %d（未真跑，不计入通过）"
              % (PASS, PASS + FAIL, SKIP))
    if FAILED:
        print("FAILED: " + "; ".join(FAILED))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
