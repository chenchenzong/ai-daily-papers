# 辰辰的科研日报

面向开放环境机器学习研究的个人论文阅读台。网站每天检索相关论文，保留真实来源和日期，并按“重点阅读、选题拓展、背景补读”组织中文摘要、研究关联和精读建议。

在线地址：<https://chenchenzong.github.io/ai-daily-papers/>

## 主要功能

- 关注主动学习、开放世界、噪声与弱监督、联邦主动学习、大模型辅助标注、不确定性与校准。
- 分开展示当期日报、历史日报与累计论文库，支持跨日期搜索和筛选。
- 收藏、已读状态和阅读偏好保存在当前浏览器，不上传到服务器。
- GitHub Actions 每天自动更新数据；GitHub Pages 提供固定公开网址。
- AI 解读是可选增强。没有 API 密钥时，更新程序使用确定性的元数据模式，不会把密钥或私有信息写入网页。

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

## 可选的 AI 解读

若提供 OpenAI 兼容 API，更新程序会尝试生成结构化中文解读。环境变量如下：

| 名称 | 类型 | 默认值 |
| --- | --- | --- |
| `AI_API_KEY` | 密钥，可选 | 空；使用元数据模式 |
| `AI_BASE_URL` | API 地址 | `https://api.openai.com/v1` |
| `AI_MODEL` | 模型名称 | `gpt-4o-mini` |

本地示例：

```bash
export AI_API_KEY="your-key"
export AI_BASE_URL="https://api.openai.com/v1"
export AI_MODEL="gpt-4o-mini"
python3 scripts/update_library.py
```

不要把 `.env`、API 密钥或带密钥的命令输出提交到仓库。ChatGPT 订阅与 API 计费是相互独立的。

## GitHub 设置

目标仓库为 `chenchenzong/ai-daily-papers`，默认分支应为 `main`。

1. 在仓库 **Settings → Pages** 中，将发布来源设为 **GitHub Actions**。
2. 在 **Settings → Actions → General → Workflow permissions** 中允许工作流读写仓库内容。若 `main` 有分支保护，还需允许本工作流提交 `public/data/*.json`；工作流不会强制推送。
3. 可在 **Settings → Secrets and variables → Actions** 中添加：
   - Secret：`AI_API_KEY`（可选）。
   - Variable：`AI_BASE_URL`（可选）。
   - Variable：`AI_MODEL`（可选）。
4. 进入 **Actions → Update papers and deploy Pages → Run workflow** 进行首次手动运行。需要回溯时，可在 `backfill_days` 中填写正整数，例如 `90`。

工作流行为：

- 推送到 `main`：校验、测试、构建并部署，不重新抓取论文。
- 定时或手动运行：先更新数据，再校验、测试和构建；全部通过后，仅提交 `public/data/` 下的 JSON，并在同一次运行中部署。
- 定时表达式为 `0 0 * * *`，即 UTC 00:00、北京时间每天 08:00。GitHub 高负载时实际启动可能稍有延迟。
- 数据没有变化时不会产生空提交；如果远端分支在运行期间发生竞争更新，普通推送会安全失败，不会覆盖他人的提交。
- GitHub 可能停用长期无仓库活动的公开仓库定时任务；若 Actions 页面显示计划任务已停用，手动重新启用并运行一次即可。

## 公开数据与安全边界

这是公开仓库和公开 GitHub Pages 网站。以下内容会被任何人读取、复制或索引：

- `public/data/` 中的论文元数据、中文解读、研究关联、历史日报和更新状态。
- `config/topics.json` 中的检索主题与公开研究偏好。
- Git 历史中曾经提交过的旧版本；以后从当前文件删除，不代表它从历史中消失。

因此，不应写入未公开研究材料、私人笔记、个人身份凭据、付费全文、访问令牌或其他敏感数据。`AI_API_KEY` 只应配置为 GitHub Actions Secret，并只在后端更新步骤中使用；前端构建不得引用它。

论文事实、日期和链接以原始来源为准。AI 生成内容属于辅助阅读材料，不应替代论文原文或独立核验。

## 权利说明

仓库公开不等于授予开源许可证；除非仓库所有者另行添加许可证，项目代码默认保留权利。论文标题、摘要事实、链接及其他第三方材料仍归其原权利人所有，并受各自来源条款约束。
