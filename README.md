# 辰辰的科研日报

面向开放环境机器学习研究的个人论文阅读台。网站每天检索相关论文，保留真实来源和日期，并按“重点阅读、选题拓展、背景补读”组织中文摘要、研究关联和精读建议。

在线地址：<https://chenchenzong.github.io/ai-daily-papers/>

## 主要功能

- 关注主动学习、开放世界、噪声与弱监督、联邦主动学习、大模型辅助标注、不确定性与校准。
- 分开展示当期日报、历史日报与累计论文库，支持跨日期搜索和筛选。
- 收藏、已读状态和阅读偏好保存在当前浏览器，不上传到服务器。
- GitHub Actions 每天自动更新数据；GitHub Pages 提供固定公开网址。
- 每天只为入选论文尝试生成中文解读。未配置 Cloudflare 时，继续收录原文摘要并保留已有中文导读。

## 选文与阅读

默认检索最近 7 天，按 arXiv 编号合并版本，再用题名、摘要和跨方向关键词做初筛。首页的候选数是这段时间内通过初筛的论文量。每期最多推荐 18 篇，数量不足时保留实际篇数。同日重跑保留已发布的条目，优先选择新论文和新版本，再从近期尚未上过日报的合格候选中补充。分数相近时优先覆盖不同研究方向。

在“研究画像与偏好”里点选优先方向即可调整当前浏览器的推荐顺序。侧栏显示当前筛选下的各方向篇数。搜索支持 arXiv 编号、多个关键词、会议与期刊名，筛选可组合使用。详情支持方向键连续阅读，列表模式也能预览摘要。

## CCF A 标记

可直接打开[全部 CCF A 标记](https://chenchenzong.github.io/ai-daily-papers/?view=ccf)或[已核实发表](https://chenchenzong.github.io/ai-daily-papers/?view=ccf&status=verified)。切换发表状态后可收藏当前网址。个人阅读偏好和搜索词保留在当前浏览器。

按 [CCF 第七版目录](https://www.ccf.org.cn/Academic_Evaluation/By_category/)匹配与研究方向相关的 20 个会议和 16 个期刊，范围见 `scripts/venues.py`。不根据摘要或模型猜测发表状态。排除在审、投稿、Workshop、Findings、短文等不符合分级要求或证据不足的记录。自动规则无法保证覆盖所有别名与稿件类型，未标注不代表未发表。

- “作者注明录用”来自 arXiv 的录用说明或尚缺完整出版信息的作者书目。
- “作者注明发表”来自作者提供的出版书目信息。
- “已核实发表”有可追溯的出版方或 DBLP 记录。对带有相符 DOI 的部分 IEEE 期刊，更新程序会用 Crossref 核验期刊名、题名、首作者姓、DOI 和出版日期。每轮最多查询 3 条，失败时保留原有证据级别。

除当期检索外，每次正常更新还会轮换复查最多 50 篇历史预印本的 arXiv 元数据。历史日报只同步发表标记，保留原导读、选文和日期。点击标记可核对依据。

## 技术结构

- React + TypeScript + Vite 静态前端。
- `public/data/` 中的 JSON 是网站的持久数据源。
- Python 更新脚本负责检索、规范化、去重和生成日报。
- 一个 GitHub Actions 工作流完成数据更新、内容校验、测试、构建、数据提交和 Pages 部署。

重要数据文件：

| 路径 | 用途 |
| --- | --- |
| `public/data/library.json` | 累计论文库 |
| `public/data/feed.json` | 当前一期及首页信息 |
| `public/data/archive.json` | 历史日报索引 |
| `public/data/editions/YYYY-MM-DD.json` | 每日独立归档 |
| `public/data/status.json` | 最近一次更新状态与水位线 |
| `config/topics.json` | 检索主题、关键词和研究偏好 |

## 本地运行

需要 Node.js 22+、pnpm 10+ 和 Python 3.13+。

```bash
pnpm install --frozen-lockfile
pnpm dev
```

校验、测试和构建：

```bash
python3 scripts/validate_content.py
pnpm test
BASE_PATH=/ai-daily-papers/ pnpm build
```

本地增量更新：

```bash
python3 scripts/update_library.py
```

首次补查较长时间窗口时，可以使用：

```bash
python3 scripts/update_library.py --backfill-days 90
```

更新程序默认使用 `config/topics.json`，并写入 `public/data/`。更多调试选项可通过 `python3 scripts/update_library.py --help` 查看。

## 开启免费中文解读

自动更新使用 Cloudflare Workers AI 托管的 [GPT-OSS-120B](https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/)。只提交公开的论文标题和摘要，浏览网站、搜索或收藏都不会调用模型。无需 OpenAI API 密钥。

**请仅使用 Workers Free 账号。** [Cloudflare 计费说明](https://developers.cloudflare.com/workers-ai/platform/pricing/)列明账号每天共享 10,000 Neurons，北京时间每天 08:00 重置。免费计划额度用完后请求失败。Workers Paid 可产生超额费用，脚本无法用专用令牌核实套餐。若准备升级，请先移除仓库中的令牌。

1. 确认账号保持 Workers Free，在 [Workers AI 控制台](https://dash.cloudflare.com/?to=%2F%3Aaccount%2Fai%2Fworkers-ai) 选择 **Use REST API**，复制 Account ID。选择 **Create a Workers AI API Token**，把令牌限制在当前账号的 Workers AI 权限内。详见[官方说明](https://developers.cloudflare.com/workers-ai/get-started/rest-api/)。
2. 进入[仓库的 Actions Secrets](https://github.com/chenchenzong/ai-daily-papers/settings/secrets/actions)，点两次 **New repository secret** 分别添加下表中的值。不要将令牌发到聊天、代码或截图中。
3. 在[工作流](https://github.com/chenchenzong/ai-daily-papers/actions/workflows/update-and-deploy.yml)选择 **Run workflow**，分支保持 `main`。勾选“仅验证 Cloudflare 连接”可以用一篇公开摘要测试凭据和中文解读格式，不提交数据，也不部署网站。
4. 日报会按原计划每天更新。若需立即更新，可在不勾选测试选项时手动运行。运行摘要会列出尝试次数和成功数。同一版本已有中文解读时会跳过生成，因此两项都可能为零。

| Repository secret | 内容 |
| --- | --- |
| `CLOUDFLARE_ACCOUNT_ID` | 32 位十六进制 Account ID |
| `CLOUDFLARE_API_TOKEN` | 专用 Workers AI 令牌，只填令牌本身 |

每次最多尝试 18 篇，每篇一次，每次最多输出 4,096 tokens。这个上限只限制单次运行，免费额度由 Cloudflare 的账号套餐控制。遇到额度、限流、认证或权限错误时停止本轮调用。回答截断、格式错误或网络异常时保留原文或上一版解读。更新程序不会自动切换到付费接口。

论文详情会显示解读来源，支持对照英文原摘要。`status.json` 的 `aiAttempted` 和 `aiEnriched` 分别记录本轮尝试与新生成数量。已有解读不计入新生成数量。没有新增解读时可直接在论文详情查看历史来源。

## GitHub 设置

目标仓库为 `chenchenzong/ai-daily-papers`，默认分支应为 `main`。

1. 在仓库 **Settings → Pages** 中，将发布来源设为 **GitHub Actions**。
2. 在 **Settings → Actions → General → Workflow permissions** 中允许工作流读写仓库内容。若 `main` 有分支保护，还需允许本工作流提交 `public/data/*.json`；工作流不会强制推送。
3. 如需自动中文解读，请按上文配置两个仓库 Secret。
4. 进入 **Actions → Update papers and deploy Pages → Run workflow** 进行首次手动运行。需要回溯时，可在 `backfill_days` 中填写正整数，例如 `90`。

工作流行为：

- 北京时间 08:07 首次检查，08:37、09:43、12:17 补查。避开 UTC 整点，实际运行时间仍受 [GitHub 调度](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)影响。
- 每次检查读取 `main` 最新提交。今天还没生成日报时，检索、校验、测试、构建全部通过才会提交 `public/data/` 下的 JSON 并发布。手动更新可重新检索，单独测试 Cloudflare 连接时跳过发布。
- 今天已完成检索时，补查只核对线上日报。内容一致就跳过，线上落后或无法核实时复用仓库已有数据重新发布，不再调用 AI。即使没有新论文或部分导读缺失，也不会因为补查重复生成。
- 向 `main` 推送后照常构建并部署。北京时间 08:00 后推送时若仍然缺少当期数据，会顺带补更。
- 数据没有变化时不会产生空提交；如果远端分支在运行期间发生竞争更新，普通推送会安全失败，不会覆盖他人的提交。
- GitHub 可能停用长期无仓库活动的公开仓库定时任务；若 Actions 页面显示计划任务已停用，手动重新启用并运行一次即可。

## 公开数据与安全边界

这是公开仓库和公开 GitHub Pages 网站。以下内容会被任何人读取、复制或索引：

- `public/data/` 中的论文元数据、中文解读、研究关联、历史日报和更新状态。
- `config/topics.json` 中的检索主题与公开研究偏好。
- Git 历史中曾经提交过的旧版本；以后从当前文件删除，不代表它从历史中消失。

请勿写入未公开研究材料、私人笔记、个人身份凭据、付费全文、访问令牌或其他敏感数据。Cloudflare 凭据只在 Actions 后端更新步骤中使用，前端构建不得引用它们。

论文事实、日期和链接以原始来源为准。AI 生成内容属于辅助阅读材料，不应替代论文原文或独立核验。

## 权利说明

仓库公开不等于授予开源许可证；除非仓库所有者另行添加许可证，项目代码默认保留权利。论文标题、摘要事实、链接及其他第三方材料仍归其原权利人所有，并受各自来源条款约束。
