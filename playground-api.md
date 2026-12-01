# Playground API 与提交说明

## 已验证的只读接口

| 方法与路径 | 用途 | 本次情况 |
| --- | --- | --- |
| GET /api/auth/me | 核对令牌归属与平台入口 | 认证成功 |
| GET /api/challenges/{id} | 取题面 content、resources、ARM 编号、公开评分元数据 | 九题均读取成功 |
| GET /api/arm/{percent-encoded-id} | 把 ARM 版本解析成题仓、提交哈希和大文件引用 | 九题均读取成功，题仓 README 的 SHA-256 与元数据匹配 |
| GET /api/docs、GET /api/docs/compete-and-submit、GET /api/protocol | 文档索引、CLI 流程和通用 ARM 协议 | 均读取成功 |
| GET /api/me/attempts 或 playground attempt list | 日后查账号名下的提交记录，可用 CLI 按题目筛选 | 官方 CLI 支持 |
| GET /api/attempts/{id} 或 playground status --attempt-id ID | 查询已知 attempt 的当前状态 | 在有正式 attempt 后使用 |

鉴权头为 Authorization: Bearer，按官方 CLI 读取 PLAYGROUND_TOKEN 或自身凭据配置。把真实凭据放到环境或凭据管理器中。GitHub 的发布授权与 Playground 的评测授权分开保管。

[API 与 Agent](https://play.bohrium.com/dashboard/api) · [CLI 官方流程](https://play.bohrium.com/api/docs/compete-and-submit) · [ARM 协议](https://play.bohrium.com/api/protocol) · [开发者接口](https://play.bohrium.com/api/docs/dev/AGENT_API.md)

## 送评前的本地操作

1. 先从 [地大第二期页面](https://play.bohrium.com/station/cugb/p2) 打开该题的 Guide，核对题目 ID、校赛口径与当前剩余名额。题面要求准备评测环境的 /app/submission，目录根直接包含 SKILL.md、GITHUB_URL.txt 和实际依赖的 UTF-8 文本资源。运行后由平台保存 /app/output，正式用例和对照材料由平台组织。
2. 将该题自己的目录作为 CLI --outputs 的输入。不要传整个仓库或九题总包。若该题 Guide 有更新的操作要求，按题面执行。无论学校赛榜单或通用平台是否出现更多机会，执行本次委托的一题一机会约束。
3. 使用对应的真实 Agent 日志，先做 `playground trace validate --trace SESSION.jsonl`。Codex 常见是本机历史文件，按实际选取，并检查轨迹是否夹带凭据。校验失败先辨别日志是否属于支持的真实格式。平台的正式评测轨迹由评测器记录。
4. 可做完全无提交的 `playground submit --challenge-id ID --outputs SKILL_DIR --trace SESSION.jsonl --bundle-out local-check.zip --dry-run`。CLI 0.1.59 源码在创建 attempt 和上传之前从 dry-run 分支返回。本人预检时不加 --cite，避免预检中的引用解析请求。打开 ZIP，检查题目 ID、manifest、outputs/SKILL.md、outputs/GITHUB_URL.txt、相对依赖和 trace 完整性。通用打包通过只验证材料结构。
5. 每题 GITHUB_URL.txt 第一行为该题可匿名访问的 GitHub 目录。本题目录就是提交目录，无需第二行。发布和核验链接提供加分材料，记分由正式评审完成。

## 正式提交的接口与次数

CLI 文档描述的后续正式过程是把作品和轨迹打包，创建 attempt，再上传。在当前已核对的 CLI 0.1.59 代码中，创建入口是 POST /api/challenges/{id}/attempts，打包件发到官方 Worker 的 /uploads。通用 ARM 文档另有 POST /api/attempts/{id}/bundle 的 multipart 接口。两者的接收位置和过程不同，实际调用以题目 Guide 和该站点现行 CLI 为准。

正式提交后保存 attempt ID 与 X-Request-ID。遇到超时，先只读查有无已创建的 attempt；若已有，向组织方核对并按该 ID 处理上传恢复。通用 CLI 支持 --attempt-id 复用原记录，须确认此赛道当前接收方式。正式评测前请确认比赛身份关联、所选校赛分站和题号。此次全部 Playground 请求仅用于只读获取，归档检查在本地执行。
