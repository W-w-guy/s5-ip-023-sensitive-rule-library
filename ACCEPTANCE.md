# 验收说明（ACCEPTANCE）— S5-IP-023 敏感内容规则库

三条验收标准逐条对应。每条的「实际输出原文」都是从真实运行里逐字抄回来的，不是概述。
复核命令都在包内、都能直接跑通。

一键全量复跑：

```bash
python verify.py
```

Windows 侧实测：`SUMMARY 17/17 PASS | SKIP 0`（完整日志 `docs/verify_win.log`）；
Ubuntu 24.04 / Python 3.12.3 侧实测：`SUMMARY 17/17 PASS | SKIP 0`（`docs/verify_ubuntu.log`）。

## 验收证据（四元组）

AC1 原文：60 条虚构标注句（3 类各 20 条）上规则召回率 ≥ 90%（pytest 报告）
判定方式：60 条虚构标注句（3 类各 20 条）上规则召回率 ≥ 90%（pytest 报告） —— 召回定义写死并公开：被至少一条**同类** flag 覆盖的 gold 标注数 ÷ gold 总数，覆盖指 span 区间含 gold 子串且 flag_type 相同（标错类型不算命中）。总召回之外另按类分别算，防「一类满分、另一类不及格，合计仍过线」。边界：90% 的阈值在 20 条里容得下 2 条漏检，故另加逐类格式规则断言，否则某一种格式规则整体失效也能过线。反证（判据有判别力）：把业务规则整体关掉，召回必须掉到阈值以下，实测 0.6667 < 0.90。
复核命令：python -m pytest -v -s tests/test_ac1_recall.py
实际输出原文：[AC1] gold=60  hit=60  recall=1.0000  threshold=0.90
[AC1] class=third_party_personal   recall=1.0000 (20/20)
[AC1] class=unpublished_business   recall=1.0000 (20/20)
[AC1] class=unlicensed_brand       recall=1.0000 (20/20)
[AC1] 关掉业务规则后 recall=0.6667 (40/60)
[AC1] flags=60  gold=60
[PASS] AC1 单元测试  6 passed (tests/test_ac1_recall.py)

AC2 原文：已授权品牌白名单中的品牌不被标红（有测试）
判定方式：已授权品牌白名单中的品牌不被标红（有测试） —— 六条断言：①全局白名单品牌标红 0 条；②正向对照，同一句式换成 4 个非白名单品牌必须各标红 1 条（只断言「白名单不报」是恒真风险：实现什么都不报也能通过）；③项目级白名单覆盖全局后该品牌标红 0 条；④加白一个品牌不得连带放过另一个（防白名单变通配）；⑤已授权人名不被标红；⑥配未授权人名的正向对照。边界：白名单按品牌名精确子串匹配，大小写与别名不做归一（差异会漏放行，README 已写明）。
复核命令：python -m pytest -v tests/test_ac2_whitelist.py
实际输出原文：[AC2] 白名单品牌=虚构科技 标红=0 条；非白名单 4 个各标红=[1, 1, 1, 1]；项目级加白『示例饮品』后标红=0 条
[PASS] AC2 单元测试  6 passed (tests/test_ac2_whitelist.py)

AC3 原文：修改 YAML 词表后不重启服务即生效（有测试）
判定方式：修改 YAML 词表后不重启服务即生效（有测试） —— 把 lexicon.yaml 复制到临时目录，用**同一个 Lexicon 实例**（同一个服务，中途不重建）先后两次 detect，中间只改文件，第二次结果必须跟着变。实现按 mtime+size 判变化、变了才重解析。两条边界与反证：①文件不改连跑两次结果必须逐字段相同（否则「变了」不能归因于热加载）；②reloads 计数只在文件真变时增加（否则「每次 detect 都重读」也能通过，那不是「检测到变化才重载」的语义）。另加反向用例：往词库新加一个品牌，下一次 detect 立刻报出。
复核命令：python -m pytest -v tests/test_ac3_hotreload.py
实际输出原文：[AC3] 同一实例复用=True 改文件前标红=1 条 -> 改文件后标红=0 条；文件不变 reloads+0，文件改变 reloads+1
[PASS] AC3 单元测试  6 passed (tests/test_ac3_hotreload.py)

## 全量与自检

全量单元测试（`python -m pytest -v tests`），并断言分项之和等于全量，防漏跑测试文件（分项 6+6+6+13 = 31）：
实际输出原文：[PASS] 全量单元测试  31 passed
[PASS] 契约  13 passed (tests/test_contract.py)
[PASS] 分项之和 == 全量  31 == 31

跨平台换行（买家在 Linux clone 后 `sha256sum -c` 是否成功，本机唯一能提前发现的入口）：
实际输出原文：[PASS] 被校验和覆盖的文本文件全部纯 LF  含 CR 的文件：无

变异测试（`python tools/mutate.py`）——改坏 16 处规则，每处都必须让测试变红，证明断言不是恒真：
实际输出原文：[PASS] 变异测试  MUTATION PASS  CAUGHT 16 / MISSED 0 / INVALID 0 / WEAK 0

打包闸门自测（`python tools/selftest_gate.py`）——注入变异残留必须被拒，且把闸门改成无条件放行后确实放过去（证明前几条 PASS 靠闸门生效，不是巧合）：
实际输出原文：[PASS] 打包闸门自测（注入残留必须被拒 + 闸门失效时确实放行）  GATE SELFTEST PASS  PASS 7 / FAIL 0

PII 自查（`python tools/selftest_pii.py` 与 `python tools/pii_scan.py`）——先证明检测器有检出能力（每条正则各一条违规样例必须命中），再证明全树 0 命中；DEMO 计数为零则判失败，防白名单分支空转：
实际输出原文：[PASS] PII 检测器自测  SELFTEST 8/8 命中 | 误报 0
[PASS] 全树 PII 扫描 hits=0  [PASS] 无客户名称，无真实手机号/身份证号，邮箱域名全在保留域
SCANNED files=29  hits=0
DEMO 允许（明显不存在的格式）：mobile=10 idcard=7

## 注入测试（交付物被改坏时校验链必须变红）

变异测试改的是规则代码，注入测试改的是**交付物本身**：12 处逐一注入，每处都必须让 `verify.py` 变红；注入前先断言「原件全绿」，否则说明基线本身就是红的、注入没有意义。注入全程在临时副本里做，跑完比对交付树 sha256 未变。

注入输出（Windows `docs/inject_win.log`；Ubuntu `docs/inject_ubuntu.log` 同样是抓到 12/12、未抓 0、失效 0）：
INJECT PASS（抓到 12/12，未抓 0，注入失效 0）
I01 删词表品牌 / I02 清空白名单 / I03 删私事提示词 / I04 gold 类型改错 / I05 删一条标注句 / I06 改召回率 0.9500 / I07 删逐类分解表 / I08 gold 总数改 80 / I09 删 README「怎么维护词表」一节 / I10 手机号改成真实号段形态 / I11 lexicon.yaml 改 CRLF / I12 删召回率报告

## 工单【交付物】逐项对应

| 工单点名 | 包内位置 | 存在性断言 |
|---|---|---|
| 规则检测模块 | `pkg/rules.py` 的 `detect_sensitive_rules(segments, project_config)` | verify 逐项查存在且 > 200B |
| YAML 词表示例 | `data/lexicon.yaml` | 同上 |
| 60 条虚构标注句 | `data/sentences.jsonl`（3 类各 20 条，带 gold） | 同上 + 生成器幂等断言 |
| 单元测试与召回率报告 | `tests/`（31 项）、`docs/RECALL_REPORT.md` | 同上 + 盘上数字 == 现场重算 |
| README（如何维护词表） | `README.md`「怎么维护词表」一节 | 断言该节标题存在且节内 ≥ 3 行正文 |

## 边界与取舍

- 人名用**词典法**：词表 `third_party_names` 即识别全集，买家能直接数、直接改，扩人名改一行并热加载生效。通用 NER 需要模型文件，与工单「一条命令复跑」的交付方式冲突，故以词典为识别全集，扩展方式写在 README「维护词表」一节。
- 人名词典里**同时收录**主持人与已授权嘉宾：真实 NER 也会识别出他们，再由 `authorized_people` 排除。若词典里没有他们，那道排除守卫永远走不到，是死代码。
- 商业数据类以「同一句」为界，不是「同一段」。用段做范围会把相邻两句拼起来，误报率极高。
- 中文数字与年份数字（如 2026 年）都可能命中商业数据类，属规则法固有代价：宁可多标，不放过。复核人可一键取消标红。
- 品牌匹配是精确子串，不做模糊匹配与别名归一。
- 词表缺键会报错（`Lexicon.missing()`）；键存在但值为空列表是允许的，等于该规则不生效（此语义有专门用例与变异 M16 锁住）。

## 自查发现并修掉的缺陷

1. **配置项传空列表曾失效**：原实现 `cfg.get(key) or 默认值`，空列表是 falsy，会被当成「没给」而回落全局词表，于是「传 [] 关掉某一路规则」完全失效。写召回率报告的逐类消融时抓到（四档消融全 60/60 不变，看着像「规则不影响召回」，实际是消融没生效）。已改为按 `None` 判断，并用 `test_empty_list_in_config_really_disables_that_rule_family` 双查；变异 M16 专测它。
2. **本机没有换行断言**：上一版本机把 yaml 改成 CRLF 仍全绿，而买家在 Linux clone 后 `sha256sum -c` 必报 FAILED。已加纯 LF 断言 + 字节级注入 I11（文本层注入不进去，因为 Python 的 universal newlines 会把 CRLF 归一）。
3. **运行报告曾不进包**：`report/` 一度被排除出 zip，买家看不到双平台日志。已改为「进 zip、不进 SHA256SUMS」。
