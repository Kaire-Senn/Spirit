# M3 知识库规格（草案）

范围：先接乐享（员工各自授权）；RAGFlow 只做连接器，我们不部署，客户自行部署后在后台配置即可用；`kb_search` 接入审核与工作台问答。

# 一、乐享

决策：乐享走官方 MCP 服务 `https://mcp.lexiang-app.com/mcp`，标准 MCP OAuth（动态注册客户端、授权码 + PKCE S256、刷新令牌）；每个员工自己授权，检索用该员工的授权，只读。

## 做什么

1. 员工在客户端「我的账号」里连接乐享：点「连接乐享」→ 系统浏览器打开乐享登录授权页 → 授权完成后浏览器显示「已连接，可以回到小精灵」→ 客户端显示「已连接：姓名 · 企业」。可「重新授权」「断开」。
2. 审核时专家团可调用 `kb_search`，乐享部分用**发起审核的员工**的授权检索；工作台问答用提问人的授权。
3. 员工没连接或授权失效时，审核照常进行，只是不查乐享，任务进度里记一条「本次未检索乐享：未连接（或授权已过期），可在我的账号里重新授权」。

## 不做什么

- 不写乐享（不建文档、不改、不评论）。
- 不做全公司共用账号；不把乐享内容同步进 RAGFlow。
- 管理员看不到、也不能代员工授权；只能在后台看到某员工「已连接 / 未连接」。

## 流程与接口

server 是唯一的 OAuth 客户端和 MCP 客户端，令牌不下发到客户端和 worker。

| 接口 | 说明 |
| --- | --- |
| `GET /api/v1/me/lexiang` | `{connected, status: CONNECTED\|EXPIRED\|NONE, userName, companyName, connectedAt}` |
| `POST /api/v1/me/lexiang/authorize` | 生成 `state`（随机、一次性、10 分钟，Redis 里绑定当前用户）和 PKCE verifier，返回乐享授权地址 `{url}`；客户端用系统浏览器打开 |
| `GET /api/v1/lexiang/callback?code&state` | 不需要登录（浏览器发起），只认 `state`；server 用 code + verifier 换令牌，调 `whoami` 取姓名和企业，加密存库，递增该用户版本号；返回一个简单的结果页 |
| `DELETE /api/v1/me/lexiang` | 调乐享撤销接口并删除本地令牌 |

- 客户端注册：server 首次需要时向 `/oauth/register` 动态注册（回调地址 `https://<部署域名>/api/v1/lexiang/callback`），拿到的 client_id 存库复用。
- 刷新：访问令牌过期前或收到 401 时用刷新令牌续期；同一员工的刷新加行锁，避免并发审核同时刷新导致旧刷新令牌作废。刷新失败标记 `EXPIRED`，递增该员工版本号，客户端提示重新授权。
- 检索工具：用 `search_kb_embedding_search`（语义检索返回片段）；单次超时和返回条数设上限。
- 员工被停用或删除：删除其乐享令牌。

## 乐享数据（Flyway V6）

- `sp_lexiang_credential`：`user_id`（主键，外键级联删除）、`access_token_enc`、`refresh_token_enc`、`expires_at`、`lexiang_user_name`、`company_name`、`status`、`created_at`、`updated_at`。令牌用现有主密钥 AES-GCM 加密。
- `sp_oauth_client`：`provider`、`redirect_uri`、`client_id`、`client_secret_enc`（可空）、`created_at`。

## 乐享界面

- 客户端「我的账号」加乐享卡片；发起审核对话框里，未连接时显示一行提示「未连接乐享，本次不会检索乐享知识库」（不阻止发起）。
- 后台员工列表加「乐享」列（已连接 / 未连接 / 已过期），只读。

## 乐享待实测确认（需要注册一次测试客户端并由用户登录）

1. 动态注册是否接受我们的回调地址（含本地开发用的 `http://127.0.0.1:8080/...`），有没有白名单。
2. 访问令牌、刷新令牌的有效期；刷新令牌是否轮换。
3. 多企业账号登录时如何选企业；`company_from` 是否还需要。
4. 乐享 MCP 的「代理模式」下，`search_kb_embedding_search` 是直接 `tools/call` 还是经元工具转调；返回结构。
5. Java 端 MCP 客户端：自己实现 streamable-HTTP 的 `initialize` / `tools/call` 两步（不加依赖），还是引入官方 MCP Java SDK（新增依赖需同意）。倾向前者。

## 乐享验收

- 员工连接、重连、断开；两个员工各自授权互不影响，一人断开不影响另一人。
- `state` 过期、重放、被别人拿去用都失败；回调不需要登录但不能给别人绑定令牌。
- 审核：已连接时 `kb_search` 返回乐享片段；未连接、令牌过期、刷新失败、乐享超时都不让任务失败，并记录进度提示。
- 令牌不出现在任何接口响应、日志、错误日志、审计日志里。

# 二、RAGFlow 连接器（不部署，只接入）

- 后台「知识库」页：填 RAGFlow 地址和 API Key（API Key 用主密钥加密存库，接口只返回是否已填），「测试连接」调 `GET /api/v1/system/healthz` 和 `GET /api/v1/datasets`；从列出的知识库里勾选参与检索的若干个，可整体启用/停用。
- 检索按 v1.1.0 的 `POST /api/v1/retrieval`（`question`、`dataset_ids`、`page_size`、`similarity_threshold`），取 `data.chunks[]` 的 `content`、`document_keyword`、`dataset_id`、`similarity`。按 `code != 0` 判错，不依赖报错文字（1.0 起错误码有变化）。
- 没配置或已停用时，`kb_search` 只查乐享，不报错。
- 数据：`sp_kb_ragflow`（单行：`base_url`、`api_key_enc`、`dataset_ids`、`enabled`、`updated_by`、`updated_at`），与乐享两张表一起放进 V6。
- 测试：用假的 RAGFlow 服务（和现有假模型服务同样写法）覆盖成功、401、超时、`code != 0`、空结果；不连真实 RAGFlow。
- 原计划的「企业、法规、项目」三类知识库和「法规有效期」：当前只做"勾选若干知识库统一检索"。是否要按类别区分、项目知识库是否按项目隔离、法规有效期怎么来（RAGFlow 文档元数据还是我们自己登记），等真有客户部署时再定。

# 三、`kb_search`（审核与问答共用）

- worker 新增工具 `kb_search(query)`，经 server 内部接口 `POST /internal/kb/search`（任务令牌）；server 并发查乐享（发起人授权）和 RAGFlow（已配置时），合并后返回 `[{source: "lexiang"|"ragflow", title, url?, snippet, score?}]`，总条数和单条长度设上限，单个来源超时不拖累另一个。
- 两个来源都不可用时返回空结果和说明文字，不让任务失败。
- 工作台问答：`POST /api/v1/me/assistant/ask`（规格另写，依赖本节检索）。
- 每次检索记一条调用日志（来源、耗时、条数、成功与否），不记检索内容之外的令牌和密钥。
