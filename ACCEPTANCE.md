# 验收说明（ACCEPTANCE）— S5-IP-023 敏感内容规则库

三条验收标准逐条对应。每条的「实际输出原文」都是从真实运行抄回来的，不是概述。
复核命令都在包内、都能直接跑通。

一键全量复跑：

```bash
python verify.py
```

Windows 侧实测：`SUMMARY 17/17 PASS | SKIP 0`（完整日志见 `docs/verify_win.log`，
Ubuntu 侧见 `docs/verify_ubuntu.log`）。

## 验收证据（四元组）

AC1 原文：60 条虚构标注句（3 类各 20 条）上规则召回率 ≥ 90%（pytest 报告）
判定方式：召回定义写死并公开——被至少一条同类 flag 覆盖的 gold 标注数除以 gold 总数，覆盖指 span 区间含 gold 子串且 flag_type 相同。总召回之外另按类分别算，防一类满分另一类不及格但合计过线。边界：90% 的阈值在 20 条里容得下 2 条漏检，所以另加逐类格式规则断言，否则某一种格式规则整体失效也过线。反证：把业务规则关掉，召回必须掉到阈值以下。
复核命令：python -m pytest -v -s tests/test_ac1_recall.py
实际输出原文：[AC1] gold=60  hit=60  recall=1.0000  threshold=0.90
[AC1] class=third_party_personal   recall=1.0000 (20/20)
[AC1] class=unpublished_business   recall=1.0000 (20/20)
[AC1] class=unlicensed_brand       recall=1.0000 (20/20)
[AC1] 关掉业务规则后 recall=0.6667 (40/60)
[AC1] flags=60  gold=60
[PASS] AC1 单元测试  6 passed (tests/test_ac1_recall.py)

AC2 原文：已授权品牌白名单中的品牌不被标红（有测试）
判定方式：五条断言——①全局白名单品牌不报；②正向对照：同一句式换成非白名单品牌必须报出且 span 覆盖该品牌名；③项目级白名单覆盖全局后不报；④加白一个品牌不得连带放过另一个（防白名单变通配）；⑤已授权人名不被标红，配未授权人名的正向对照。只断言「白名单品牌不报」是恒真风险——实现什么都不报也通过——所以正向对照是必需的。
复核命令：python -m pytest -v tests/test_ac2_whitelist.py
实际输出原文：[AC2] 白名单品牌=虚构科技 标红=0 条；非白名单 4 个各标红=[1, 1, 1, 1]；项目级加白『示例饮品』后标红=0 条
[PASS] AC2 单元测试  6 passed (tests/test_ac2_whitelist.py)

AC3 原文：修改 YAML 词表后不重启服务即生效（有测试）
判定方式：把 lexicon.yaml 复制到临时目录，用同一个 Lexicon 实例（同一个服务）先后两次 detect，中间只改文件、不重建实例，第二次结果必须跟着变。实现按 mtime+size 判变化、变了才重解析。边界与反证两条：①文件不改连跑两次结果必须逐字段相同（否则「变了」不能归因于热加载）；②reloads 计数只在文件真变时增加（否则「每次 detect 都重读」也能通过，那不是检测到变化才重载的语义）。另加反向用例：新加一个品牌到词库，下一次 detect 立刻报出。
复核命令：python -m pytest -v tests/test_ac3_hotreload.py
实际输出原文：[AC3] 同一实例复用=True 改文件前标红=1 条 -> 改文件后标红=0 条；文件不变 reloads+0，文件改变 reloads+1
[PASS] AC3 单元测试  6 passed (tests/test_ac3_hotreload.py)

## 全量与自检

全量单元测试：python -m pytest -v tests
实际输出原文：[PASS] 全量单元测试  31 passed
[PASS] 分项之和 == 全量  31 == 31
（分项 6+6+6+13 = 31，与全量相等，防漏跑测试文件）

变异测试：python tools/mutate.py
实际输出原文：MUTATION PASS  CAUGHT 16 / MISSED 0 / INVALID 0 / WEAK 0 —— 16 处分别改坏置信度、手机号边界、邮箱形态、句切分、人名长度上下限、detector 名、私事词循环、业务规则循环、品牌白名单守卫、人名白名单守卫、数字共现要求、排序、两个热加载分支、配置空列表语义，每处都使 2~10 条用例变红。全部变异只在临时副本做，交付树 22 个文件 sha256 全程未变。

打包闸门自测：python tools/selftest_gate.py
实际输出原文：GATE SELFTEST PASS  PASS 7 / FAIL 0 —— 干净树放行；注入 M1~M5 残留各被拒绝且点名 rc=2；把闸门改成无条件放行后注入的残留确实过去了（证明前 5 条 PASS 靠闸门生效，不是巧合）。

PII 自查：python tools/selftest_pii.py 与 python tools/pii_scan.py
实际输出原文：SELFTEST 8/8 命中 | 误报 0
SCANNED files=29  hits=0
DEMO 允许（明显不存在的格式）：mobile=10 idcard=7（为零则判失败，防白名单分支空转）

注入测试（交付物被改坏时校验链必须变红）：python tools/inject.py
实际输出原文：INJECT PASS（抓到 12/12，未抓 0，注入失效 0）
逐条：I01 删词表品牌 / I02 清空白名单 / I03 删私事提示词 / I04 gold 类型改错 / I05 删一条标注句 / I06 改召回率 0.9500 / I07 删逐类分解 / I08 gold 总数改 80 / I09 删 README「怎么维护词表」一节 / I10 手机号改成真实号段形态 / I11 lexicon.yaml 改 CRLF / I12 删召回率报告 —— 12 处全部被抓，且原件在全绿状态下才能开始注入（元测试）。

## 边界与取舍

- 人名用**词典法**：词表 `third_party_names` 即识别全集，买家能直接数、直接改，扩人名改一行并热加载生效。通用 NER 需要模型文件，与工单「买家一条命令复跑」的交付方式冲突，故本单以词典为识别全集，扩展方式写在 README「维护词表」一节。
- 人名词典里**同时收录**主持人与已授权嘉宾：真实 NER 也会识别出他们，再由 `authorized_people` 排除。若词典里没有他们，那道排除守卫永远走不到，是死代码。
- 商业数据类以「同一句」为界，不是「同一段」。用段做范围会把相邻两句拼起来，误报率极高。
- 中文数字与年份数字（如 2026 年）都可能命中商业数据类，属规则法固有代价：宁可多标，不放过。复核人可一键取消标红。
- 品牌匹配是精确子串，不做模糊匹配与别名归一。
- 词表缺键会报错（`Lexicon.missing()`），键存在但值为空列表是允许的，等于该规则不生效。
