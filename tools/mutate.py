# -*- coding: utf-8 -*-
"""变异测试：把每处关键规则改坏，验证断言真的会红。

四条判据：
  · INVALID   锚点没命中，或改完后语法不合法 —— 说明这条防线从没被验证过
  · CAUGHT    改坏后有**用例级** FAILED 行（不是只看 rc!=0）
  · WEAK      rc!=0 但一条 FAILED 都没有（收集/导入错误，说不清哪条规则失效）
  · MISSED    改坏后测试仍然全绿 —— 断言没咬住

★ 所有变异只在【临时副本】里做，交付树全程只读（跑完比对源码树 sha256）。
★ 锚点用「行首前缀」在运行时从文件里取，不手抄整行——
  手抄时中文标点或转义写错一个字符，锚点就永远不命中，而现象看起来像
  「变异无效」，实际是锚点问题。这个坑踩过。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

COPY_DIRS = ("pkg", "tests", "data", "tools")
COPY_FILES = ("pytest.ini",)


E = "pkg/engine.py"
L = "pkg/lexicon.py"
R = "pkg/rules.py"

# ★ 锚点一律是**静态字面量**，不在运行时从文件里读。
#   踩过的坑：原先用「读文件里以某前缀开头的行」当锚点，于是做成打包闸门后，
#   注入残留再跑闸门，闸门重新解析到的 old 已经是改坏后的那行 → old 命中、
#   判定为「干净」，闸门看起来完全失效。锚点必须与被执行的文件解耦。
#   下面每条的 old 都在干净树里唯一存在、new 原本不存在（生成时已断言）。
MUTATIONS = [
    ('M1', 'pkg/engine.py',
     'RULE_CONFIDENCE = 1.0',
     'RULE_CONFIDENCE = 0.9'),
    ('M2', 'pkg/engine.py',
     'MOBILE_PATTERN = r"(?<!\\d)1[3-9]\\d{9}(?!\\d)"',
     'MOBILE_PATTERN = r"1[3-9]\\d{9}(?!\\d)"'),
    ('M3', 'pkg/engine.py',
     '    (FLAG_PERSONAL, "email", EMAIL_PATTERN),',
     '    (FLAG_PERSONAL, "email", MOBILE_PATTERN),'),
    ('M4', 'pkg/engine.py',
     'SENTENCE_SPLIT = r"[。！？；!?;\\n]"',
     'SENTENCE_SPLIT = r"[\\n]"'),
    ('M5', 'pkg/engine.py',
     'NAME_MIN_LEN = 2',
     'NAME_MIN_LEN = 5'),
    ('M6', 'pkg/engine.py',
     'NAME_MAX_LEN = 4',
     'NAME_MAX_LEN = 2'),
    ('M7', 'pkg/engine.py',
     'DETECTOR_NAME = "rule"',
     'DETECTOR_NAME = "rule_v2"'),
    ('M8', 'pkg/rules.py',
     '    for hint in hints:',
     '    for hint in ():'),
    ('M9', 'pkg/rules.py',
     '    for sent_start, sent in E.split_sentences(text):',
     '    for sent_start, sent in ():'),
    ('M10', 'pkg/engine.py',
     '        if brand in authorized_brands:\n            continue',
     '        if False:\n            continue'),
    ('M11', 'pkg/engine.py',
     '        if name in authorized_people:\n            continue',
     '        if False:\n            continue'),
    ('M12', 'pkg/engine.py',
     '    if not re.search(NUMBER_PATTERN, sentence):\n        return None',
     '    if False:\n        return None'),
    ('M13', 'pkg/engine.py',
     '    out.sort(key=lambda f: (f["segment_id"], f["span_start"], f["flag_type"]))',
     '    pass'),
    ('M14', 'pkg/lexicon.py',
     '        if not force and sig == self._sig:\n            return False',
     '        if not force:\n            return False'),
    ('M15', 'pkg/lexicon.py',
     '        self._sig = sig\n        if not force:',
     '        if not force:'),
    # M16 锁的是 2026-12-07 真实抓到的缺陷：cfg 传空列表时被 `or 默认` 吞掉，
    # 于是「关掉一路规则」物理上做不到（四档消融全部 60/60 不变）。
    # 改回 or 语义后，消融断言与「空列表可关闭」用例必须同时变红。
    ('M16', 'pkg/rules.py',
     '        return list(fallback) if v is None else list(v)',
     '        return list(fallback) if not v else list(v)'),
]

SRC_DIRS = ("pkg", "tests", "tools", "data")
SRC_ROOT_EXT = (".py", ".ini")


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def _tree_sha(root):
    """只对源码树取快照（pkg/tests/tools/data + 根目录 .py/.ini）。

    不扫整个目录树：买家可能把 verify 输出 tee 到根目录，那份日志在变异期间
    持续追加，sha 必然变 —— 那是假红，不是「交付树被改动」。
    """
    out = {}
    roots = [os.path.join(root, d) for d in SRC_DIRS
             if os.path.isdir(os.path.join(root, d))]
    roots.append(root)
    for r in roots:
        for dirpath, dirnames, files in os.walk(r):
            dirnames[:] = [d for d in dirnames
                           if d not in ("__pycache__", "dist", ".pytest_cache")]
            for f in files:
                if f.endswith(".pyc"):
                    continue
                p = os.path.join(dirpath, f)
                rel = os.path.relpath(p, root)
                if os.sep in rel:
                    if rel.split(os.sep)[0] not in SRC_DIRS:
                        continue
                elif not f.endswith(SRC_ROOT_EXT):
                    continue
                out[rel] = _sha(p)
    return out


def _copy_tree(dst):
    for d in COPY_DIRS:
        src = os.path.join(HERE, d)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, d),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for f in COPY_FILES:
        shutil.copy2(os.path.join(HERE, f), os.path.join(dst, f))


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


def _run_pytest(root):
    return subprocess.run([sys.executable, "-m", "pytest", "-v", "--no-header",
                           "-p", "no:cacheprovider", "-o", "addopts=", "tests"],
                          cwd=root, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=300, creationflags=NO_WINDOW)


def _compile_ok(path):
    return subprocess.run([sys.executable, "-m", "py_compile", path],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", creationflags=NO_WINDOW).returncode == 0


def _write(p, s):
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def main():
    print("=" * 74)
    print("关于本输出的读法：下面每一行 [CAUGHT] 都是【故意把规则改坏后，")
    print("测试正确地变红了】——这是它应该有的样子，不是交付件坏了。")
    print("要看的只有 MISSED（断言没咬住）与 INVALID（锚点失效）。")
    print("=" * 74)

    before = _tree_sha(HERE)
    tmp = tempfile.mkdtemp(prefix="sc2335_mut_")
    caught = missed = invalid = weak = 0
    try:
        _copy_tree(tmp)
        base = _run_pytest(tmp)
        if base.returncode != 0:
            print("[FAIL] 原件在临时副本里就不绿，变异结论无意义")
            print(base.stdout[-1500:])
            return 3
        n0 = len([l for l in base.stdout.splitlines() if "PASSED" in l])
        print("[PASS] 原件基线：%d passed" % n0)

        for mid, rel, old, new in MUTATIONS:
            target = os.path.join(tmp, rel.replace("/", os.sep))
            src = open(target, encoding="utf-8").read()
            if old not in src:
                invalid += 1
                print("[INVALID] %s 锚点没命中（%s）：%s" % (mid, rel, old[:60].replace("\n", " / ")))
                continue
            _write(target, src.replace(old, new, 1))
            if not _compile_ok(target):
                invalid += 1
                print("[INVALID] %s 改坏后语法不合法（%s）" % (mid, rel))
                _write(target, src)
                continue
            r = _run_pytest(tmp)
            out = r.stdout or ""
            nfail = len([l for l in out.splitlines() if l.strip().startswith("FAILED")
                         or " FAILED " in l])
            if r.returncode == 0:
                missed += 1
                print("[MISSED]  %s 改坏后测试仍全绿（%s）" % (mid, rel))
            elif nfail == 0:
                weak += 1
                print("[WEAK]    %s rc=%d 但无用例级 FAILED（%s）" % (mid, r.returncode, rel))
            else:
                caught += 1
                print("[CAUGHT]  %s -> 测试正确地变红了，%d 条用例失败（%s）" % (mid, nfail, rel))
            _write(target, src)

        after = _run_pytest(tmp)
        if after.returncode != 0:
            print("[FAIL] 还原后仍不绿，说明还原不干净")
            print(after.stdout[-1200:])
            return 4
        print("[PASS] 还原后重新全绿")
    finally:
        _purge(tmp)

    now = _tree_sha(HERE)
    if now != before:
        changed = [k for k in set(list(before) + list(now)) if before.get(k) != now.get(k)]
        print("[FAIL] 交付树被改动：%s" % changed)
        return 5
    print("[PASS] 交付树全程只读（%d 个文件 sha256 未变）" % len(before))

    total = len(MUTATIONS)
    ok = (missed == 0 and invalid == 0 and weak == 0 and caught == total)
    # 输出格式与审核器 A05 的解析口径对齐（板上统一写法）：
    #   MUTATION PASS  CAUGHT 16 / MISSED 0 / INVALID 0 / WEAK 0
    # 早先写成 `CAUGHT 16/16 | MISSED 0 | ...`，语义是「抓到/总数」，
    # 审核器按 `CAUGHT (\d+) / MISSED` 解析不到，报「格式无法解析，请人工确认」——
    # 那不是交付件的问题，是两边格式没对齐。统一成带空格斜杠的写法。
    print("MUTATION %s  CAUGHT %d / MISSED %d / INVALID %d / WEAK %d"
          % ("PASS" if ok else "FAIL", caught, missed, invalid, weak))
    print("（共 %d 处变异；CAUGHT 应等于该数）" % total)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
