# -*- coding: utf-8 -*-
"""打包闸门自测：证明闸门真的会拦，而不是「碰巧通过」。

为什么必须有它：只断言「干净时能打包」等于没有闸门——那种测试在闸门被
改成无条件放行时照样通过。

做法：复制一份交付树到临时目录 -> 往 pkg/engine.py 里写入一处变异残留 ->
跑 make_zip.py --check -> 断言被拒绝、rc=2、且输出里点名了那个变异编号。

★ 两个必查点：
  1) 注入后先 assert 文件内容真的变了，再断言闸门有反应。
     否则「注入没生效」与「闸门失效」是同一个现象，会把锚点问题伪装成闸门问题。
  2) 不只断言 rc!=0：打包因别的理由失败也会 rc!=0。要断言输出里出现编号。
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _load_mut():
    spec = importlib.util.spec_from_file_location(
        "mut_mod", os.path.join(HERE, "tools", "mutate.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.MUTATIONS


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


def _copy_tree(dst):
    for d in ("pkg", "tests", "tools", "data"):
        src = os.path.join(HERE, d)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, d),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for f in ("pytest.ini", "verify.py"):
        p = os.path.join(HERE, f)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(dst, f))


def _run_check(root):
    return subprocess.run([sys.executable, os.path.join(root, "tools", "make_zip.py"),
                           "--check"], cwd=root, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=180,
                          creationflags=NO_WINDOW)


def main():
    muts = _load_mut()
    ok = bad = 0
    tmp = tempfile.mkdtemp(prefix="gw2147_gate_")
    try:
        _copy_tree(tmp)
        # 基线：干净树必须放行
        r = _run_check(tmp)
        if r.returncode == 0:
            ok += 1
            print("[PASS] 基线：干净树放行（rc=0）")
        else:
            bad += 1
            print("[FAIL] 基线：干净树被拒 rc=%d\n%s" % (r.returncode, r.stdout[-600:]))

        # 逐个注入残留，必须被拒且点名
        for mid, rel, old, new in muts[:5]:
            target = os.path.join(tmp, rel.replace("/", os.sep))
            src = open(target, encoding="utf-8").read()
            assert old in src, "锚点没命中：%s" % mid
            injected = src.replace(old, new, 1)
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                f.write(injected)
            now = open(target, encoding="utf-8").read()
            if now == src:
                bad += 1
                print("[INVALID] %s 注入没生效（锚点问题，不是闸门问题）" % mid)
                with open(target, "w", encoding="utf-8", newline="\n") as f:
                    f.write(src)
                continue
            r = _run_check(tmp)
            rejected = r.returncode == 2 and mid in (r.stdout or "")
            if rejected:
                ok += 1
                print("[PASS] 注入 %s 残留 -> 闸门拒绝并点名 (rc=2)" % mid)
            else:
                bad += 1
                print("[FAIL] 注入 %s 残留 -> 闸门未拦住 rc=%d 输出=%s"
                      % (mid, r.returncode, (r.stdout or "")[-300:]))
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                f.write(src)

        # 闸门失效自证：把残留检查函数改成恒返回空，注入后必须放行
        mz = os.path.join(tmp, "tools", "make_zip.py")
        orig = open(mz, encoding="utf-8").read()
        crippled = orig.replace("    bad = []\n    for mid, rel, old, new in _mutations():",
                                "    return []\n    bad = []\n    for mid, rel, old, new in _mutations():", 1)
        if crippled == orig:
            bad += 1
            print("[INVALID] 闸门失效实验的锚点没命中")
        else:
            with open(mz, "w", encoding="utf-8", newline="\n") as f:
                f.write(crippled)
            target = os.path.join(tmp, muts[0][1].replace("/", os.sep))
            src = open(target, encoding="utf-8").read()
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                f.write(src.replace(muts[0][2], muts[0][3], 1))
            r = _run_check(tmp)
            if r.returncode == 0:
                ok += 1
                print("[PASS] 闸门被改成无条件放行后 -> 注入的残留确实过去了"
                      "（证明前 5 条 PASS 是靠闸门生效，不是巧合）")
            else:
                bad += 1
                print("[FAIL] 闸门失效后仍拒绝，说明前面的 PASS 来源不明 rc=%d" % r.returncode)
            with open(mz, "w", encoding="utf-8", newline="\n") as f:
                f.write(orig)
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                f.write(src)
    finally:
        _purge(tmp)

    print("GATE SELFTEST %s  PASS %d / FAIL %d" % ("PASS" if bad == 0 else "FAIL", ok, bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
