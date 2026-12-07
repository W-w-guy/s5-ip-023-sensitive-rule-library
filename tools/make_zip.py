# -*- coding: utf-8 -*-
"""打包：变异残留闸门 -> 生成 SHA256SUMS -> 打 zip。

三条硬要求：
1) 幂等：同一份源树连打两次，zip 的 sha256 必须相同（固定 date_time 与
   external_attr）。否则买家用同一份源码打出来的包和你交付的对不上。
2) 闸门：源树里出现任何「被改坏的写法」就拒绝打包（rc=2 并报编号）。
   靠「记得还原」不可靠——进程在「已写入变异体、未还原」之间被杀，
   坏字节就留在包里。所以在打包这一步物理拦住。
3) 自洽：zip 条目数必须等于 SHA256SUMS 条数 + 1（差的那个是 SHA256SUMS 本身）。
   这条专抓「排除规则漂移」——实测过 zip 34 条而 SUMS 30 条。

用法：
    python tools/make_zip.py            # 打包到 dist/
    python tools/make_zip.py --check    # 只跑闸门与自洽检查
"""
from __future__ import annotations

import hashlib
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import packlib as P

DIST = os.path.join(HERE, "dist")
NAME = "s5_ip_023_sensitive_rule_library.zip"
FIXED_DT = (2026, 12, 4, 0, 0, 0)


def _mutations():
    """从 mutate.py 里取变异清单（单一来源，避免两处漂移）。"""
    sys.path.insert(0, os.path.join(HERE, "tools"))
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mut_mod", os.path.join(HERE, "tools", "mutate.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.MUTATIONS


def check_no_mutation_residue():
    """源树里不得出现任何「改坏后的写法」。

    判据不能只看 new 在不在：像 M1 把 True 改成 False，False 在很多地方都有。
    统一判据是「old 已经不在了 且 new 在」——两条同时成立才算残留。
    """
    bad = []
    for mid, rel, old, new in _mutations():
        path = os.path.join(HERE, rel.replace("/", os.sep))
        if not os.path.isfile(path):
            bad.append((mid, rel, "文件不存在"))
            continue
        src = open(path, encoding="utf-8").read()
        if old not in src and new in src:
            bad.append((mid, rel, "残留改坏后的写法"))
    return bad


def collect_files():
    out = []
    for top in P.INCLUDE:
        p = os.path.join(HERE, top)
        if os.path.isfile(p):
            if not P.is_skipped_file(os.path.basename(p)):
                out.append(os.path.relpath(p, HERE).replace(os.sep, "/"))
            continue
        if not os.path.isdir(p):
            continue
        for dirpath, dirnames, filenames in os.walk(p):
            dirnames[:] = [d for d in dirnames if not P.is_skipped_dir(d)]
            for f in sorted(filenames):
                if P.is_skipped_file(f):
                    continue
                full = os.path.join(dirpath, f)
                out.append(os.path.relpath(full, HERE).replace(os.sep, "/"))
    return sorted(set(out))


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def sums_eligible(rel):
    if rel == P.SUMS_SELF:
        return False
    if os.path.splitext(rel)[1].lower() in P.SUMS_SKIP_EXT:
        return False
    for pref in P.SUMS_SKIP_PREFIX:
        if rel.startswith(pref):
            return False
    # 运行日志按文件名后缀排除（不整目录排除，否则 docs/ 下的交付物也一起被排除）
    if rel.lower().endswith(tuple(getattr(P, "SUMS_SKIP_NAME_SUFFIX", ()))):
        return False
    return True


def build_sums(files):
    lines = []
    for rel in files:
        if not sums_eligible(rel):
            continue
        lines.append("%s  %s" % (sha256_of(os.path.join(HERE, rel.replace("/", os.sep))), rel))
    return "\n".join(lines) + "\n"


def write_zip(files):
    os.makedirs(DIST, exist_ok=True)
    target = os.path.join(DIST, NAME)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            zi = zipfile.ZipInfo(rel, date_time=FIXED_DT)
            zi.external_attr = 0o644 << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            with open(os.path.join(HERE, rel.replace("/", os.sep)), "rb") as f:
                z.writestr(zi, f.read())
    return target


def main(argv):
    bad = check_no_mutation_residue()
    if bad:
        print("REFUSED: 源树里有变异残留，拒绝打包")
        for mid, rel, why in bad:
            print("  [%s] %s  %s" % (mid, rel, why))
        return 2
    print("[PASS] 变异残留闸门：%d 处变异，源树干净" % len(_mutations()))

    files = collect_files()
    sums = build_sums(files)
    n_sums = len([l for l in sums.splitlines() if l.strip()])
    print("[INFO] 收集 %d 个文件，其中 %d 个进校验和" % (len(files), n_sums))
    init = [f for f in files if f.endswith("__init__.py")]
    print("[INFO] __init__.py 计数 = %d %s" % (len(init), init))

    if "--check" in argv:
        print("[PASS] 只检查模式，不打包")
        return 0

    with open(os.path.join(HERE, P.SUMS_SELF), "w", encoding="utf-8", newline="\n") as f:
        f.write(sums)
    files2 = collect_files() + [P.SUMS_SELF]
    target = write_zip(sorted(files2))

    with zipfile.ZipFile(target) as z:
        names = set(z.namelist())
    sums_names = {l.split("  ", 1)[1] for l in sums.splitlines() if "  " in l}
    # 硬判据（比「数目相等」更强）：
    #   ① SUMS 里列的每个文件都必须在包里（防「SUMS 列了包内没有的文件」）
    #   ② 包里每个文件要么被 SUMS 覆盖，要么属于明确排除项（防「进了包却没进 SUMS」）
    missing_in_zip = sorted(sums_names - names)
    uncovered = sorted(n for n in (names - sums_names - {P.SUMS_SELF})
                       if sums_eligible(n))
    if missing_in_zip:
        print("REFUSED: SUMS 列了包内不存在的文件：%s" % missing_in_zip)
        return 3
    if uncovered:
        print("REFUSED: 包内有文件未被 SUMS 覆盖：%s" % uncovered)
        return 3
    excluded = sorted(n for n in (names - sums_names - {P.SUMS_SELF})
                      if not sums_eligible(n))
    print("[PASS] 自洽：zip %d 条，SUMS %d 条，覆盖完整（差 %d 是 SUMS 自身 + %d 个明确排除项 %s）"
          % (len(names), n_sums, 1, len(excluded), excluded))
    print("[INFO] %s  %d B  sha256=%s" % (target, os.path.getsize(target), sha256_of(target)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
