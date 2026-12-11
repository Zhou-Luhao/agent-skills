# oura

Oura Ring 数据查询与健康报告技能。通过 Oura Cloud API v2 拉取戒指监测数据，支持按维度查询、按日/周/月生成可视化报告。

> **English summary** — Query Oura Ring data via the Oura Cloud API v2 and generate visual health reports
> for a day, a week or a month. Covers all 19 Oura collection endpoints. Pure Python 3.9+ (stdlib only),
> OAuth2, offline self-contained HTML + Markdown output.
>
> **Report content is rendered in Chinese.** The rest of this README is in Chinese; the CLI documents
> itself via `python3 scripts/oura.py --help`.

- 触发方式见 [`SKILL.md`](SKILL.md)
- 接口与字段口径见 [`references/api.md`](references/api.md)
- 报告结构与交付契约见 [`references/reports.md`](references/reports.md)

## 能力

**查询**——14 个语义化维度，任意时间窗：

```bash
query sleep --last 3          # 近三天睡眠
query spo2 --last 5           # 近五天血氧
query heartrate --start 2026-11-01 --end 2026-11-10
query --list                  # 列出全部维度
```

**报告**——日/周/月三种周期，产物为**自包含 HTML**（内联 SVG，无外链、无脚本，离线可打开）+ Markdown 摘要。默认写入系统「下载」目录下的 `oura` 子目录。

**数据覆盖**——19 个 collection 端点全覆盖（18 个数据域 + `personal_info`）：

| 族 | 端点 |
|---|---|
| 日键（13） | `daily_sleep` `daily_readiness` `daily_activity` `daily_spo2` `daily_stress` `daily_resilience` `daily_cardiovascular_age` `vO2_max` `sleep` `sleep_time` `tag` `workout` `session` |
| 区间（2） | `rest_mode_period` `enhanced_tag` |
| 时序（2） | `heartrate` `ring_battery_level` |
| 无日期（1） | `ring_configuration` |
| 单文档（1） | `personal_info` |

缺失的数据域在报告中显式标注「无数据」，不会静默消失。

## 前置准备

1. 在 [cloud.ouraring.com/oauth/applications](https://cloud.ouraring.com/oauth/applications) 注册一个 API Application
2. 把回调地址 `http://localhost:8080/callback` 加入 redirect_uri 白名单（端口可改，但必须与白名单逐字一致）
3. 准备 `OURA_CLIENT_ID` 与 `OURA_CLIENT_SECRET`

凭据读取顺序：进程环境变量 → `~/.config/oura-skill/env`（`KEY=VALUE`，权限 600）。

> **为什么需要配置文件**：GUI 启动的进程（含多数 agent harness）不加载 `~/.zshenv`/`~/.zshrc`，只写在 shell 配置里的变量对这类进程不可见。把凭据写进配置文件可保证任何启动方式都能读到。

凭据与 token 只保存在本机 `~/.config/oura-skill/`（权限 600），**不会**进入仓库、报告或日志。

## 安装

```bash
cp -R agent-skills/oura ~/.dsh/skills/oura        # DeepSeek Harness
cp -R agent-skills/oura ~/.claude/skills/oura     # Claude Code
cp -R agent-skills/oura ~/.agents/skills/oura     # Codex / Copilot / Gemini CLI 等
```

## 使用

### 首次授权

OAuth2 授权码流程，采用**两步粘贴式**握手——agent 环境收不到 localhost 回调，因此不起本地服务：

```bash
# 1. 打印授权 URL（同时尽力尝试打开浏览器）
python3 scripts/oura.py authorize

# 2. 浏览器授权后，把地址栏完整的回调 URL 交回
python3 scripts/oura.py authorize --redirect-url 'http://localhost:8080/callback?code=...&state=...'
```

页面显示「无法访问 localhost」属正常——地址栏里已带 `code`。token 有效期 30 天，之后自动刷新。

### 命令

| 子命令 | 作用 |
|---|---|
| `authorize` | 两步 OAuth 授权 |
| `check` | 凭据存在性、token 有效期、scope、账号摘要 |
| `fetch` | 按窗口拉取并合并进本地缓存（`--refresh` 强制重拉） |
| `query <维度>` | 单维度查询，支持 `--last N` / `--start --end` / `--json` |
| `daily` / `weekly` / `monthly` | 生成报告，`--date` 指定锚点，`--out` 指定输出目录 |

```bash
python3 scripts/oura.py check
python3 scripts/oura.py fetch --start 2026-11-01 --end 2026-11-30   # 预拉取进缓存
python3 scripts/oura.py query sleep --last 3
python3 scripts/oura.py daily --date 2026-11-12
python3 scripts/oura.py weekly                    # 周一至周日
python3 scripts/oura.py monthly --date 2026-11    # 自然月
```

退出码：`0` 成功 · `2` 参数错 · `3` 未授权 · `4` API 错误 · `5` 该窗口无数据。

## 报告形态

深色数据看板，单文件自包含：

- **头部**：日期（或周期）是主标题，下面一句话说明当天状态，右侧是准备度大数字
- **今日总览**：准备度 / 睡眠 / 活动三个环形仪表，各带近 7 天迷你走势线
- **关键生理指标**：最低心率、平均夜间心率、HRV、体温偏差、血氧、呼吸频率，以及呼吸紊乱指数、心血管年龄、脉搏波速度；日报附「与昨天变化」，周报为周期均值附「较上期变化」
- **睡眠分析**（占整行）：睡眠效率环、睡眠时间线、睡眠阶段分布、睡眠评分细分、「我的判断」、全宽的 5 分钟睡眠分期图、小睡与休息模式
- **准备度构成与身体信号解读**：九项贡献因子（低于 70 用橙色标出）；✓ / ! 信号各一条
- **活动**：活动评分、步数与活动目标完成、活动热量、中高强度活动、久坐占比、活动负荷判断、活动评分构成
- **近 7 天趋势**：七项指标的变化、走势线、较 7 日均值与状态（向好 / 需留意 / 稳定），以及趋势总结与「需要注意」
- **今日建议与行动**：独立的整块区域——训练灯号（绿 / 黄 / 红灯）、五项运动建议、「今天只做 3 件事」，其后是今日一句话与明日重点关注
- **其余**：全天心率曲线、压力与恢复、恢复力、VO2max、就寝建议、锻炼 / 会话 / 标签 / 增强标签、戒指电量与型号（型号 / 颜色 / 硬件代数均显示中文）
- **周/月报**：同一套视觉，内容为周期级——本期总览与较上期、本期睡眠（阶段占比环形图、按日睡眠结构、睡眠时间分布）、本期活动、本期压力、每日评分趋势折线与每日报表、周期汇总、环比、最佳最差日、本期总结与下期建议、事件统计

设计上的几条约定：

- 颜色只表示指标归属，不表示好坏；需要留意的数值统一用橙色，偏低用红色
- 图表的刻度文字全部是 HTML，任何宽度下都保持可读
- 1200px / 860px / 640px 三档响应式，手机上为单列
- 进度条底槽与背景的对比度不低于 3:1

所有 API 枚举值（压力总结、恢复力等级、就寝建议状态、锻炼类型与强度、会话类型与心情）同样显示中文，映射表之外的未知值回落为 API 原值。

灯号、信号解读、建议与一句话均由规则根据报告中的数值生成（见 `references/reports.md`「指标口径」），不做诊断、不预测分数。

HTML 页脚与 Markdown 顶部标注技能版本（与 `SKILL.md` 的 `metadata.version` 一致），便于追溯报告由哪一版代码生成。

所有动态文本均转义（含 SVG 文本节点与属性），用户自由文本不会破坏页面结构。

## 开发

纯 Python 3.9+ 标准库实现，无第三方依赖：

| 模块 | 职责 |
|---|---|
| `scripts/oura.py` | CLI 入口与子命令编排 |
| `scripts/oura_auth.py` | 两步授权、token 存储与刷新 |
| `scripts/oura_client.py` | 端点族分发、分页、429 重试、缓存 |
| `scripts/aggregate.py` | 日/周/月聚合（纯函数，无 IO），含近 7 天窗口与前一日对比 |
| `scripts/fmt.py` | 数值与单位换算后的字符串格式（时长、带符号数值、百分比） |
| `scripts/insights.py` | 规则文案：等级、训练灯号、信号解读、趋势总结、建议与一句话 |
| `scripts/render.py` | SVG 图表（环形仪表、走势线、环形图、睡眠分期图等，刻度为 HTML）与 HTML/Markdown 渲染 |

```bash
python3 -m unittest discover -s scripts/tests -v
```

214 个测试。**不访问网络**：HTTP 层用 `unittest.mock` 替换，数据用 `scripts/fixtures/` 下的固定样例（生产路径不读取该目录）。

## 已知限制

- **数据延迟**：睡眠数据需用户打开 Oura App 才同步，当天报告可能显示「无数据」
- **心率拉取较慢**：5 分钟粒度，长窗口需多页拉取
- **跨时区**：日键族采用 API 返回的 `day`（睡眠结束当天本地日），时序族按系统本地时区切日；旅行时两者可能错位
- **依赖账号历史**：恢复力、VO2max 等域需要 Oura 积累足够历史才会产出数据

## 许可

[MIT](../LICENSE) © 2026 ZhouLuhao