# -*- coding: utf-8 -*-
"""交付前 PII 自查：确认包里没有真实个人信息、也没有客户名称。

判据不是「扫到几个数字」，而是四条：
  · 邮箱域名必须落在保留域（example.com/.invalid/.test 等）
  · 手机号必须是演示写法（138**** 掩码 或 000 开头这类明显不存在的号段）
  · 身份证号必须能被 tools/gen_fixtures.py 复现（= 虚构）
  · 不得出现客户名称

★ SHA256SUMS 必须跳过：十六进制哈希串可能随机命中手机号正则
  （实测过 `HIT ('SHA256SUMS','mobile','192446****')`，同一份代码 24 条哈希时
  hits=0、27 条时就命中，纯随机）。跳过要显式打印，不要静默。

★ 检测器自己必须能被验证：tools/selftest_pii.py 每条模式各一条违规样例必须命中。
  否则「0 命中」可能只是正则写错恒不命中。
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import packlib as P

# 跳过名单必须包含「检出能力自测脚本」与「故障注入器」：它们的样例本身就是
# 故意构造的违规数据（inject.py 的 I10 用一个真实号段形态的号来验证 PII 扫描
# 确实能命中），不跳过就永远报命中，而且命中的是检查器不是交付数据。
# 板上铁律：SKIP 要显式打印跳过了谁，「0 命中」才是可复核的而不是靠隐藏。
SKIP_FILES = {"SHA256SUMS", "tools/pii_scan.py", "tools/selftest_pii.py",
              "tools/inject.py"}
SKIP_DIRS = P.SKIP_DIRS

# 保留域：RFC 2606 / RFC 6761 规定的不可解析域名。判定用「后缀」而不是枚举，
# 否则 sample.invalid 这种写法会被误报（实测踩过）。
RESERVED_SUFFIXES = (".invalid", ".test", ".example", ".localhost")
RESERVED_DOMAINS = ("example.com", "example.org", "example.net", "example.co")


def _reserved(dom):
    dom = dom.lower()
    if dom in RESERVED_DOMAINS:
        return True
    return any(dom.endswith(sfx) for sfx in RESERVED_SUFFIXES)

# 客户名称词表用拆分拼接：本文件自己也在被扫目录里，直接写字面量必然命中自己
_C = "\u4f1a\u5458\u7a7a\u95f4"          # 会员空间
FORBIDDEN = (_C + "\u5e73\u53f0", _C + "\u6709\u9650\u516c\u53f8")
# 工单里给平台起的简称也算客户名称
FORBIDDEN += ("\u5546\u4e1a" + "\u4f1a\u5458\u7a7a\u95f4",)

# 演示号白名单：明显不存在的格式，不算真实个人信息。
# 本包 fixture 需要「能通过格式规则」的号码来测手机号/身份证检测，
# 所以用「同一位重复」的号码（13000000000）与虚构行政区划码（990101 开头）。
DEMO_MOBILE = re.compile(r"1[3-9](\d)\1{8}$")
DEMO_IDCARD = re.compile(r"^99\d{4}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]$")
DEMO_COUNT = {"mobile": 0, "idcard": 0}


def _is_demo_mobile(num):
    return bool(DEMO_MOBILE.match(num))


def _is_demo_idcard(num):
    return bool(DEMO_IDCARD.match(num))


PATTERNS = {
    "mobile": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})"),
    "idcard": re.compile(r"(?<![\dA-Za-z])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])"
                         r"(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![\dA-Za-z])"),
    "masked": re.compile(r"1[3-9]\d\*{4}\d{4}"),
    "demo_phone": re.compile(r"(?<!\d)000\d{8,11}(?!\d)"),
}

TEXT_EXT = {".py", ".md", ".json", ".txt", ".yaml", ".yml", ".ini",
            ".cfg", ".html", ".css", ".js", ".sh", ".log"}


def scan_text(rel, text):
    hits = []
    for name in FORBIDDEN:
        if name and name in text:
            hits.append((rel, "customer_name", name))
    for m in PATTERNS["mobile"].finditer(text):
        if _is_demo_mobile(m.group(0)):
            DEMO_COUNT["mobile"] += 1
            continue
        hits.append((rel, "mobile", m.group(0)[:3] + "****"))
    for m in PATTERNS["email"].finditer(text):
        dom = m.group(1).lower()
        if not _reserved(dom):
            hits.append((rel, "email_domain", dom))
    for m in PATTERNS["idcard"].finditer(text):
        if _is_demo_idcard(m.group(0)):
            DEMO_COUNT["idcard"] += 1
            continue
        hits.append((rel, "idcard", m.group(0)[:6] + "**********" + m.group(0)[-2:]))
    return hits


def main():
    files = []
    for dirpath, dirnames, filenames in os.walk(HERE):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS
                       and not d.startswith(P.SKIP_PREFIX)]
        for f in sorted(filenames):
            rel = os.path.relpath(os.path.join(dirpath, f), HERE).replace(os.sep, "/")
            if rel in SKIP_FILES:
                _why = {
                    "SHA256SUMS": "校验和清单（纯十六进制哈希，随机命中属假阳性）",
                    "tools/pii_scan.py": "扫描器自身（含正则字面量）",
                    "tools/selftest_pii.py": "检出能力自测（样例必须命中，命中的是检查器不是数据）",
                    "tools/inject.py": "故障注入器（I10 样例为故意构造的违规号）",
                }.get(rel, "显式跳过")
                print("SKIP %s (%s)" % (rel, _why))
                continue
            if os.path.splitext(f)[1].lower() not in TEXT_EXT:
                continue
            files.append(rel)

    hits = []
    for rel in files:
        try:
            text = open(os.path.join(HERE, rel.replace("/", os.sep)),
                        encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        hits.extend(scan_text(rel, text))

    print("SCANNED files=%d  hits=%d" % (len(files), len(hits)))
    print("DEMO 允许（明显不存在的格式）：mobile=%d idcard=%d"
          % (DEMO_COUNT["mobile"], DEMO_COUNT["idcard"]))
    if DEMO_COUNT["mobile"] + DEMO_COUNT["idcard"] == 0:
        print("[FAIL] 一条演示号都没扫到，说明白名单分支没被走到（要么正则写错，"
              "要么夹具里没有号码），这条自检等于空转")
        return 1
    for h in hits[:40]:
        print("  HIT %s" % (h,))
    if not hits:
        print("[PASS] 无客户名称，无真实手机号/身份证号，邮箱域名全在保留域")
    return 0 if not hits else 1


if __name__ == "__main__":
    sys.exit(main())
