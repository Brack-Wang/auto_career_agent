# auto_career_agent

给 Codex 和其他具备浏览器工具的 agent 使用的求职工作流：岗位发现、去重、简历处理、表单核对、投递账本和回执保存。Python 工具处理本地状态；当前 agent 使用自己的浏览器和邮箱工具完成网站操作。

仓库只包含程序、空白模板和虚构测试数据。每个用户的简历、个人资料、偏好、授权、岗位记录和回执保存在项目的 `.career-private/`，默认忽略 Git。公开历史岗位清单不随此仓库发布。

## 新用户：上传简历，剩下的通过对话完成

在项目中让 agent 读取本仓库，然后说：

> 请使用 career-agent 帮我建立求职资料。我会提供简历；请提取其中的事实，集中让我确认，再询问目标岗位、地点和可用时间。把资料保存在本项目的私有目录，先帮我找岗位。

agent 会按顺序执行：

1. 导入 PDF、DOCX、TXT 或 Markdown 简历。也可以从对话开始。
2. 将提取结果保存为草稿，让用户集中确认姓名、联系方式、教育、经历和技能；未知事实保持空白。
3. 对话补齐目标岗位和地区。可用时间、远程偏好等按需要补充。
4. 保存确认后的结构化资料及可阅读的 `PROFILE.md`。用户更新简历时，只更新明确确认的内容。
5. 根据用户实际指令记录“暂停 / 搜索 / 填写和上传但不提交 / 投递”范围。用户已给出的授权可以直接记录，后续沿用同一范围。

**上传简历不会自动授权投递。** 工作资格、签证、同意条款等根据具体岗位和用户答复处理；首次建档无需填写所有可能的申请问题。手动编辑结构化资料也是可选入口，详见 [新用户流程](docs/ONBOARDING.md)。

## 在本仓库使用

需要 Python 3.10+，支持 macOS、Linux 和 Windows 的 WSL。核心工具仅用 Python 标准库。安装 Poppler 可启用 PDF 文本提取和页数检查；没有它时，agent 可以读取用户上传的附件并整理资料。扫描版 PDF 需要 agent 的视觉/OCR 工具。

```sh
git clone <this-repository-url> auto_career_agent
cd auto_career_agent
python3 career.py onboard
python3 career.py doctor
# 可选：导入本地简历；路径由当前用户提供
python3 career.py import-resume /path/to/resume.pdf
python3 career.py questions --stage discover
```

在 Codex 中打开这个目录，读取 `AGENTS.md`，并使用 `$career-agent`。支持项目 skills 的 Codex 可发现 `.agents/skills/career-agent/SKILL.md`。其他 agent 可直接读取该文件，按相同流程执行。

## 安装到已有项目

从下载或克隆的仓库运行：

```sh
python3 career.py install --project /path/to/existing-project
cd /path/to/existing-project
python3 .career-agent/career.py doctor
```

安装器复制可校验的公开文件到 `.career-agent/`，添加项目 skill，并在现有 `AGENTS.md`、`.gitignore` 末尾加入必要说明。已有项目文件和私人资料保留；重复安装可安全执行，已修改的安装文件会阻止覆盖。详细说明见 [部署与升级](docs/DEPLOYMENT.md)。

```text
project/
  .career-agent/                       程序（安装模式）
  .agents/skills/career-agent/         agent 入口
  .career-private/                     每个用户的独立资料；不提交 Git
    PROFILE.md                        自动生成的可读视图
    profile/                          已确认事实、答案、来源和确认记录
    intake/                           提取文本和待确认草稿
    documents/                        原始简历副本
    resume/                           当前确认的投递简历
    permissions.json                  当前用户的操作授权及历史
    auto_apply/config/                私人求职配置
    auto_apply/state/                 投递账本
    job_list/                         岗位、去重和发现状态
    applied_list/                     投递材料、回执和跟踪表
```

## 能力与边界

| 工作 | 所需能力 |
| --- | --- |
| 建档、简历文本导入、答案路由、岗位库存、去重账本、跟踪表 | 本地 Python |
| 判断简历事实、匹配岗位、提问、理解动态表单 | 当前 agent |
| 搜索岗位、登录、填表、上传、实际提交和获取回执 | agent 的浏览器工具与当前用户授权 |
| 邮箱验证 | 已连接的邮箱工具；工具要求本人操作时交还用户 |
| 改写并审核简历 | 用户选择 tailored 模式；独立 writer/reviewer、LaTeX、Poppler |
| 定时运行 | 当前 agent 平台的调度工具及用户明确要求 |

默认使用原版 PDF，按文件哈希保存与核对。tailored 模式默认保持母版页数，可在私有配置中修改。一次只处理一个岗位的填写和提交；未知提交结果保留在账本中，避免重复申请。工作流由 agent 执行，本仓库没有常驻浏览器机器人或已配置的定时任务。只具备文本对话能力的 agent 可以建档和规划，需要接入浏览器后才能投递。

## 开发和隐私检查

```sh
python3 tools/run_tests.py
python3 tools/privacy_check.py --worktree
python3 tools/release_manifest.py
git config core.hooksPath .githooks
git add .
python3 tools/privacy_check.py --staged
```

提交钩子检查暂存区；GitHub Actions 检查跟踪文件和测试。扫描会拒绝私人目录、简历、账本、凭据及明显的个人邮箱/本机路径；文本中的所有个人事实仍需发布者人工复核。[隐私设计](docs/PRIVACY.md) 说明覆盖范围与限制。

Agent entry: read [AGENTS.md](AGENTS.md), then the [career-agent skill](.agents/skills/career-agent/SKILL.md). Separate code paths from the private workspace. Never reuse example facts or permissions for a real person.
