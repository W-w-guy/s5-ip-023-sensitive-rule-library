# -*- coding: utf-8 -*-
"""PII 检测器自测：每条模式各一条违规样例必须命中，正常文本必须 0 命中。

为什么需要它：如果正则写错，pii_scan 恒不命中，`hits=0` 就变成假绿。
「0 命中」只有在检测器被证明有效的前提下才有意义。

★ 样例用字符串拼接构造，避免本文件自身被扫成命中。
★ 另配一条「演示号白名单不能太宽」的反证：真正的号码（非重复位）必须被抓。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))

import pii_scan as P

CASES = [
    ("手机号（非演示）", "联系" + "137" + "1234" + "5678", "mobile"),
    ("邮箱非保留域", "admin" + "@" + "corp-mail.cn", "email_domain"),
    ("身份证号（非演示）", "310104" + "19900101" + "1232", "idcard"),
    ("客户名称A", P.FORBIDDEN[0], "customer_name"),
    ("客户名称B", P.FORBIDDEN[1], "customer_name"),
    ("客户名称C", P.FORBIDDEN[2], "customer_name"),
]

CLEAN = [
    "示例邮箱 contact@example.com 属保留域",
    "更长的保留域 sample.invalid 也应放行",
    "演示号码 13000000000 是同一位重复，明显不存在",
    "演示身份证 990101" + "19900101" + "1234 用虚构行政区划码",
]


def main():
    ok = bad = 0
    for name, text, want in CASES:
        kinds = {h[1] for h in P.scan_text("selftest", text)}
        if want in kinds:
            ok += 1
            print("[PASS] %s -> 命中 %s" % (name, want))
        else:
            bad += 1
            print("[FAIL] %s -> 期望 %s，实得 %s" % (name, want, kinds))

    fp = 0
    for text in CLEAN:
        hits = P.scan_text("selftest", text)
        if hits:
            fp += 1
            print("[FAIL] 正常文本被误报：%s -> %s" % (text, hits))

    # 白名单不能宽到把真号码也放过：非重复位的号码必须命中
    not_demo = "139" + "1234" + "5678"
    if P._is_demo_mobile(not_demo):
        bad += 1
        print("[FAIL] 演示号白名单把普通号码 %s 误判为演示号" % not_demo)
    else:
        ok += 1
        print("[PASS] 演示号白名单不吞普通号码")
    if P._is_demo_mobile("13000000000") and P._is_demo_idcard("990101199001011234"):
        ok += 1
        print("[PASS] 演示号白名单能识别两种演示写法")
    else:
        bad += 1
        print("[FAIL] 演示号白名单没识别出演示写法")

    print("SELFTEST %d/%d 命中 | 误报 %d" % (ok, len(CASES) + 2, fp))
    return 0 if (bad == 0 and fp == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
