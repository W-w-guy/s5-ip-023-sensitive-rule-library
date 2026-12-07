# -*- coding: utf-8 -*-
"""词表加载与热加载（文件修改后不重启服务即生效）。

热加载的实现：每次 detect 前读文件 mtime+size，变了才重新解析。
不用 watchdog 之类需要常驻线程的方案——本单是纯函数 + 配置读取，
买家要能一条命令复跑，不能依赖守护进程。

★ 词表全部虚构：品牌名用「示例饮品」「样例云」这类明显虚构的写法。
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

DEFAULT_LEXICON = os.path.join(os.path.dirname(_HERE), "data", "lexicon.yaml")


def _fallback_parse(text):
    """极简 YAML 子集解析（只在没有 PyYAML 时用）。

    只支持本单 lexicon.yaml 用到的形态：顶层 key: 后面跟 `- 值` 列表，
    值可以是纯量或带引号的字符串。复杂 YAML 请装 PyYAML。
    """
    import re as _re
    data = {}
    cur = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not line.startswith((" ", "\t")) and line.endswith(":"):
            cur = line[:-1].strip()
            data[cur] = []
            continue
        m = _re.match(r"^\s*-\s*(.+?)\s*$", line)
        if m and cur is not None:
            val = m.group(1)
            if (val.startswith('"') and val.endswith('"')) or \
               (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            data[cur].append(val)
            continue
        m2 = _re.match(r"^\s*([A-Za-z_]+):\s*(.+?)\s*$", line)
        if m2 and cur is not None:
            v = m2.group(2)
            if (v.startswith('"') and v.endswith('"')) or \
               (v.startswith("'") and v.endswith("'")):
                v = v[1:-1]
            if not isinstance(data.get(cur), list):
                data[cur] = {}
            data[cur][m2.group(1)] = v
    return data


def parse_yaml(text):
    """优先 PyYAML，缺库时退回内置子集解析器。两条路径结果必须一致（有交叉测试）。"""
    try:
        import yaml
        return yaml.safe_load(text) or {}
    except Exception:
        return _fallback_parse(text)


REQUIRED_KEYS = ("brand_library", "authorized_brands", "third_party_names",
                 "authorized_people", "business_metric_words", "private_topic_hints")


class Lexicon:
    """词表容器。load(path) 后可用 .data；文件变了 .refresh() 会自动重解析。"""

    def __init__(self, path=None):
        self.path = path or DEFAULT_LEXICON
        self._sig = None
        self.data = {}
        self.reloads = 0
        self.refresh(force=True)

    def _signature(self):
        st = os.stat(self.path)
        return (int(st.st_mtime_ns), st.st_size)

    def refresh(self, force=False):
        """文件没变就不重解析；变了就重解析并计数（计数用来证明热加载真的发生过）。"""
        sig = self._signature()
        if not force and sig == self._sig:
            return False
        with open(self.path, encoding="utf-8") as f:
            self.data = parse_yaml(f.read())
        self._sig = sig
        if not force:
            self.reloads += 1
        return True

    def get(self, key, default=None):
        v = self.data.get(key)
        return default if v is None else v

    def missing(self):
        return [k for k in REQUIRED_KEYS if k not in self.data]
