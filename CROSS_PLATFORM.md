# 跨平台验证记录（CROSS PLATFORM）

## 一、两侧环境

| | 本机 | 验证机 |
|---|---|---|
| 系统 | Windows 11 | Ubuntu 24.04 (VM) |
| Python | 3.11.7 | **3.12.3** |
| pytest | 9.1.1 | **7.4.4** |
| PyYAML | 6.0.3 | **6.0.1** |

Python 与 pytest 大版本都不同，是刻意选不同环境，用来暴露「只在本机能跑」的问题。

## 二、两侧结论

| 项 | Windows | Ubuntu |
|---|---|---|
| `verify.py` SUMMARY | **17/17 PASS (SKIP 0)** | **17/17 PASS (SKIP 0)** |
| 分项测试 | AC1 6 / AC2 6 / AC3 6 / 契约 13 | 同左 |
| 全量单元测试 | 31 passed | 31 passed |
| 分项之和 == 全量 | 31 == 31 | 31 == 31 |
| 召回率（AC1） | 60/60 = 1.0000，逐类各 20/20 | 同左 |
| 关掉业务规则后召回 | 0.6667 (40/60) | 同左 |
| 变异测试 | CAUGHT 16 / MISSED 0 / INVALID 0 / WEAK 0 | 同左 |
| 注入测试（交付物被改坏） | 抓到 12/12 · 未抓 0 · 失效 0 | 同左（`docs/inject_ubuntu.log`） |
| 打包闸门自测 | GATE SELFTEST PASS 7 / FAIL 0 | 同左 |
| PII 检测器自测 | SELFTEST 8/8 命中 · 误报 0 | 同左 |
| `sha256sum -c SHA256SUMS` | 27 条全 OK | 27 条全 OK，0 条 FAILED |

完整日志：`docs/verify_win.log`、`docs/verify_ubuntu.log`、`docs/mutate_win.log`、`docs/inject_win.log`、`docs/inject_ubuntu.log`。

Ubuntu 侧是从 GitHub 全新 `git clone` 后独立跑的（不是拷目录）：先 `sha256sum -c` 27 条全 OK，
再跑 `verify.py` 与 `tools/inject.py`，跑完重跑 `tools/gen_recall_report.py` 后校验和仍 27 条全 OK。
召回率报告在两侧的 sha256 同为 `02473236b8167603…`，即生成幂等且跨平台一致。

★ `docs/` 下的日志**打进 zip 但不进 SHA256SUMS**。理由：日志会随每次补记而变，
纳入校验和会让「改日志 → SUMS 变 → zip 变」形成循环；而买家真正要验的是代码与
数据有没有被改，日志本身不需要防篡改。所以 `sha256sum -c` 报 27 条 OK 是完整的，
不是漏了 4 条。

## 三、包内文件逐字节一致（27 个文件）

在 Ubuntu 上对解压后的每个文件算 sha256，与本机同名文件逐个比对：

```
比对文件数 27   差异 0
```

覆盖 `pkg/` 4 个、`tests/` 5 个、`tools/` 9 个、`data/` 2 个、`docs/RECALL_REPORT.md`，
以及 `verify.py`、`pytest.ini`、`README.md`、`ACCEPTANCE.md`、`CROSS_PLATFORM.md`、`DATA_PROVENANCE.md`。

**这是怎么做到的**：所有文本文件写盘时显式 `newline="\n"`。Python 在 Windows
用文本模式写文件默认是 CRLF，同一份 `.md` 两侧 sha256 必然不同——比 md5 会
100% 假阴性。所以跨平台一致不是运气，是写文件时就规定好了换行。

## 四、为什么 zip 的 sha256 两侧会不同（这不是缺陷）

同一份源码在 Windows 与 Ubuntu 上分别打包，**zip 文件本身的 sha256 必然不同**：
zlib 是各平台自己的实现，deflate 输出字节不一样。

所以跨平台比较的对象是**包内文件内容**（上面第三节 24 个文件逐字节相同），
不是 zip 字节。买家拿到 zip 后用 `sha256sum -c SHA256SUMS` 校验的也是包内
文件，与 zip 字节无关。

同平台连打两次 zip 的 sha256 相同（`make_zip.py` 固定了 `date_time` 与
`external_attr`）。跨平台不保证，也不该保证。

## 五、双轨词表解析在两侧都一致

`PyYAML` 优先，缺库时退回内置子集解析器。两侧 PyYAML 版本不同（6.0.3 / 6.0.1），
而 60 条标注句的召回结果逐条相同——这证明交付件不依赖特定版本的第三方库。

更直接的一步：`test_yaml_parse_two_paths_agree` 在同一个文件上分别用 PyYAML
和内置解析器解析，断言两者的六个键与全部取值完全一致。买家不装 PyYAML
也能跑到同样的结论。

## 六、Ubuntu 侧怎么复现

```bash
# 1. 全新目录（不要在旧目录重复解压：残留的 SHA256SUMS 会造成假 FAILED）
mkdir -p /tmp/fresh && cd /tmp/fresh && unzip -q /path/to/s5_ip_023_sensitive_rule_library.zip

# 2. 先验校验和
sha256sum -c SHA256SUMS

# 3. 跑全量
python3 -u verify.py
```

`verify.py` 里所有子进程调用都带 `encoding="utf-8", errors="replace"`。
Windows 默认按 GBK 解码子进程输出，中文会乱码，不能依赖默认编码。
所有 `subprocess` 都带 `creationflags=CREATE_NO_WINDOW`（仅 Windows），
否则变异测试要跑 16 轮 pytest，会满屏弹命令行黑窗。
