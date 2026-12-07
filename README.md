# 敏感内容规则库（S5-IP-023）

给个人 IP 内容助手的转写稿做规则级标红：他人信息、未公开商业数据、未授权品牌。
规则只负责**标红**，删不删由员工决定——本模块不做任何改写。

纯函数，不调用模型、不联网。

## 交付物

| 工单要求 | 包内位置 |
| --- | --- |
| 规则检测模块 | `pkg/rules.py`（`detect_sensitive_rules`）+ `pkg/engine.py`（规则与格式） |
| YAML 词表示例 | `data/lexicon.yaml` |
| 60 条虚构标注句 | `data/sentences.jsonl`（3 类各 20 条） |
| 单元测试 | `tests/`（4 个文件，28 项） |
| **召回率报告** | `docs/RECALL_REPORT.md`（由 `tools/gen_recall_report.py` 现场重算生成） |
| README（如何维护词表） | 本文件「维护词表」一节 |

包内 `SHA256SUMS` 覆盖 24 个文件（代码与数据；`docs/` 下的运行日志打进 zip
但不进校验和，因为它们会随补记而变）：

```bash
sha256sum -c SHA256SUMS
```

## 快速开始

```bash
python verify.py                 # 一键全量复跑（约 1 分钟，含变异与闸门自测）
python -m pytest -v tests        # 28 项单元测试
python -c "from pkg.rules import detect_sensitive_rules; ..."   # 见下方示例
```

可选依赖：`PyYAML`。**不装也能跑**——缺库时用内置的子集解析器，
两条路径结果一致（有交叉测试 `test_yaml_parse_two_paths_agree`）。

## 契约

```python
from pkg.rules import detect_sensitive_rules

segments = [{"segment_id": "S001", "text": "去年营收是 3800 万元。"}]
flags = detect_sensitive_rules(segments, project_config=None, lexicon=None)
# [{'segment_id': 'S001', 'span_start': 0, 'span_end': 17,
#   'flag_type': 'unpublished_business',
#   'reason': '未公开商业数据：指标词「营收」与本句数字共现',
#   'confidence': 1.0, 'detector': 'rule'}]
```

字段名按工单原文，不改名：`segment_id` / `span_start` / `span_end` /
`flag_type` / `reason` / `confidence` / `detector`。

`span` 是**左闭右开**的字符下标，对段原文，不做任何归一化偏移。

## 三类规则

### 1) `third_party_personal` 他人信息

| 子类 | 判据 | 边界 |
|---|---|---|
| 手机号 | `1[3-9]` 开头 11 位 | 前后不得紧邻数字（防订单号、时间戳误判） |
| 邮箱 | 常规邮箱形态 | — |
| 身份证号 | 18 位，含出生日期位 | 前后不得紧邻字母数字 |
| 第三人私事 | 词表命中（他家孩子 / 他离婚 / 他住院 …） | 不要求出现具体人名 |
| 未授权人名 | 人名词典命中，排除主持人与已授权嘉宾 | 词典法，不用通用 NER（见下） |

**关于「本地 NER」的实现方式**：工单写的是「本地 NER」，本模块用**人名词典法**
实现：`data/lexicon.yaml` 里的 `third_party_names` 就是被识别的全集，
词表本身就是交付物之一，买家能直接数、直接改。

为什么用词典而不是模型：本模块要求纯函数、不联网、一条命令即可复跑，
模型文件会引入版本与下载依赖。词典法的边界因此是明确的——**词典外的人名不会被识别**，
扩人名就改 `third_party_names` 一行，热加载立即生效（见下方「维护词表」）。
若需要泛化到词典外，可在同一接口上接入本地 NER 模型，`detect_sensitive_rules`
的返回结构不变。

★ 人名词典里**同时收录**主持人与已授权嘉宾。真实 NER 也会把他们识别出来，
再由 `authorized_people` 排除。若词典里根本没有他们，
`if name in authorized_people: continue` 这道守卫就永远走不到，是死代码——
那条防线等于不存在，而变异测试也抓不到。这一点由
`test_authorized_people_are_in_the_name_library` 锁住。

### 2) `unpublished_business` 未公开商业数据

**指标词与数字必须在同一句共现**才命中。这是工单原文的限定词，也是本类最容易写错的地方：

```python
# 命中：同句既有「营收」又有「3800」
detect([{"segment_id": "A", "text": "去年营收是 3800 万元。"}])

# 不命中：指标词在第一句、数字在第二句
detect([{"segment_id": "B", "text": "去年营收表现不错。今年我们招了 30 个人。"}])

# 不命中：只有指标词没有数字
detect([{"segment_id": "C", "text": "客户名单已经整理好了，回头给你。"}])
```

用「段」而不是「句」做范围会把相邻两句拼起来，误报率极高。
句切分用 `[。！？；!?;换行]`，常量在 `pkg/engine.py::SENTENCE_SPLIT`。

命中的 span 覆盖**整句**——判定依据是「同句共现」，只标指标词或只标数字
都会让复核人看不出因果。

### 3) `unlicensed_brand` 未授权品牌

在品牌词库中、但不在项目「已授权品牌白名单」里。

白名单优先级：项目级 `project_config["authorized_brands"]` 覆盖全局
`lexicon.yaml` 的 `authorized_brands`。这样一份词表可以服务多个项目。

## 词表热加载

改 `data/lexicon.yaml` **不需要重启**。`Lexicon` 每次 detect 前比较文件的
`mtime + size`，变了才重解析：

```python
from pkg.lexicon import Lexicon
lex = Lexicon("data/lexicon.yaml")
detect(segs, None, lex)          # 读到的是当前文件
# —— 此时编辑 lexicon.yaml，往 authorized_brands 加一行 ——
detect(segs, None, lex)          # 同一实例，结果立刻跟着变
```

`lex.reloads` 计数只在该文件真的变化时增加。没有变化就不重解析——
「每次 detect 都重读」也能让结果变，但那不是「检测到变化才重载」的语义，
而且实测会让单条耗时涨 3 倍。

## 三处容易写错的地方

**① 召回率 100% 不等于防线有效。** 60 条夹具上召回是 60/60，但要看
`test_recall_drops_when_a_rule_is_disabled`：把业务规则关掉后召回掉到
40/60 = 0.6667。指标必须带能打破它的开关，否则「≥90%」等于没测。

**② 90% 的阈值容得下 2 条漏检。** 20 条里漏 2 条正好 0.90 仍过线，所以
「某一种格式规则整体失效」不会把召回压到阈值以下。必须按类立断言——
`test_recall_per_class` 与 `test_each_format_kind_is_detected_separately`
分别守这两层。

**③ 白名单类断言必须配正向对照。** 只断言「白名单品牌不报」是恒真风险：
实现如果什么都不报也通过。所以每条都要有「换成非白名单品牌必须报」的对照。

## 目录结构

```
pkg/engine.py      规则中心（可变异开关 + 格式规则 + 句切分 + 共现判定 + 去重）
pkg/rules.py       detect_sensitive_rules 主入口
pkg/lexicon.py     词表加载与热加载（PyYAML 优先，内置子集解析器兜底）
data/lexicon.yaml  虚构词表（品牌 / 人名 / 指标词 / 私事提示词 / 白名单）
data/sentences.jsonl  60 条虚构标注句（3 类各 20 条，含 gold）
tests/             28 项单元测试（AC1 6 / AC2 5 / AC3 5 / 契约 12）
tools/gen_sentences.py  标注句生成器（字面量 + --check）
tools/mutate.py         变异测试（15 处，只在临时副本里做）
tools/make_zip.py       打包 + 变异残留闸门 + 校验和自洽
tools/packlib.py        排除清单唯一来源（zip 与 SUMS 共用）
tools/pii_scan.py       PII 与客户名称自查（含演示号白名单）
tools/selftest_pii.py   检测器自测（每条模式一条违规样例）
tools/selftest_gate.py  闸门自测（注入残留必须被拒）
verify.py               一键复跑
```

## 怎么维护词表

改 `data/lexicon.yaml` 即可，改动即时生效。六个键都是必需的，缺键
`Lexicon.missing()` 会报出来，不会静默当空表继续跑：

| 键 | 用途 |
|---|---|
| `brand_library` | 全部待判品牌 |
| `authorized_brands` | 本项目的已授权白名单 |
| `third_party_names` | 人名词典（含主持人/已授权嘉宾，由下一项排除） |
| `authorized_people` | 主持人与已授权嘉宾 |
| `business_metric_words` | 未公开商业数据的指标词 |
| `private_topic_hints` | 第三人私事提示词 |

改完跑 `python -m pytest -v tests` 确认没有回归。

## 已知边界

- 人名用词典法，不识别词典外的新人名。要覆盖更多人名就扩 `third_party_names`。
- 中文数字与阿拉伯数字都支持（`NUMBER_PATTERN`），但「三千八百」这类
  不带单位的写法与「2026 年」这类年份数字都会命中——属于规则法的固有代价：
  宁可多标，不放过。复核人可一键取消标红。
- 品牌匹配是精确子串，不做模糊匹配与别名归一。
- 词表缺键会报错；键存在但值是空列表是允许的（等于该规则不生效）。
