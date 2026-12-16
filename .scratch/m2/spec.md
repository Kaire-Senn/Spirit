# M2 专家组与任务体验 接口规格

范围：后台导入、启停、配置、测试 WorkBuddy 专家包；员工客户端走通「选项目 → 上传报告 → 选专家组和档位 → 发起审核 → 看进度 → 逐条确认 → 导出」。知识库选择在 M3 接入，项目的新建和编辑、工作台统计在 M4。

通用约定沿用根 `CLAUDE.md`：REST + Bearer；错误为 HTTP 状态码 + `{code,message}`；`/api/v1/me/**` 按项目成员校验，非成员一律 404；`Cache-Control: no-store`；时间为 ISO-8601 UTC。

## 1 数据库（Flyway V3，只新增不改 V1/V2）
`sp_expert_package` 新增列：
- `display_name VARCHAR(255) NOT NULL DEFAULT ''`：界面显示名（取专家包 `displayName`，没有时同 `name`）。
- `tags JSON NULL`、`quick_questions JSON NULL`：字符串数组。
- `model_id BIGINT NULL`：该专家组用的模型，外键 `sp_model(id)`，`ON DELETE SET NULL`；为空时沿用 M1 规则（排序最前的已启用模型）。
- `imported_at DATETIME(6) NULL`、`imported_by BIGINT NULL`。

## 2 后台接口（ADMIN）
| 接口 | 说明 |
| --- | --- |
| `GET /api/v1/admin/expert-packages` | 列表：`{id, code, name, displayName, description, type, leadAgent, members, scripts, tags, quickQuestions, modelId, modelName, enabled, importedAt}` |
| `POST /api/v1/admin/expert-packages/import`（multipart `file`，可选 `replace=true`） | 只收 `.zip`，≤50MB；解压后总大小 ≤200MB、条目 ≤5000；拒绝绝对路径、`..`、符号链接、设备文件。zip 顶层只有一个目录且其中有 `.codebuddy-plugin/plugin.json` 或 `plugin.json` 时以该目录为包根，否则以 zip 根为包根。先解到 `SPIRIT_PACKAGE_ROOT/.import-<随机>/`，调 worker `/internal/packages/parse` 校验，通过后原子移动到 `SPIRIT_PACKAGE_ROOT/<code>/`（`code` 取包 `name`，只允许 `[a-z0-9][a-z0-9._-]{0,63}`，否则 400）。同 code 已存在：不带 `replace` 返回 409 `{code:"package_exists"}`；带 `replace` 且有 QUEUED/RUNNING 任务用它时返回 409 `{code:"package_in_use"}`，否则替换目录并更新记录（保留 `enabled`、`model_id`）。新导入的包 `enabled=false`，返回完整记录（含脚本清单），后台展示脚本清单让管理员确认后再启用。失败时清掉临时目录。写审计日志。 |
| `POST /api/v1/admin/expert-packages/scan` | 保留 M1 行为（扫描包目录登记），新登记的同样 `enabled=false`，已存在的保留 `enabled`、`model_id`。 |
| `PUT /api/v1/admin/expert-packages/{id}` | `{displayName(1-64), description(≤2000), enabled, modelId|null}`；`modelId` 必须是已启用模型且所属厂商已启用、`apiBackend=chat_completions`，否则 400。写审计日志。 |
| `POST /api/v1/admin/expert-packages/{id}/test` | 不跑审核、不产生模型费用以外的副作用：返回 `{ok, checks:[{name, ok, message}]}`，依次检查：①执行服务可连接且 Python 可用（worker `/internal/health`）；②专家包能被 worker 解析且主理人、成员、脚本与库里一致；③有可用模型（`model_id` 或回退规则），并用现有 `ProviderConnectionTester` 测该厂商连通。任一失败 `ok=false`，`message` 用员工能看懂的中文，不含路径和密钥。 |

## 3 员工端接口（登录即可，按项目成员过滤）
| 接口 | 说明 |
| --- | --- |
| `GET /api/v1/me/projects` | 本人是成员的项目：`[{id, code, name, constructionUnit, location, projectType, status, accessRole, memberCount, reportCount, taskCount, lastActivityAt}]`，按 `lastActivityAt` 倒序。ARCHIVED 项目也返回。 |
| `GET /api/v1/me/projects/{id}` | `{...上面字段, description, startDate, endDate, members:[{userId, memberName, duty, accessRole}]}` |
| `GET /api/v1/me/projects/{id}/reports` | `[{id, fileName, size, uploadedAt, uploadedByName, parseStatus, parseError, charCount, paragraphCount, tableCount}]` 倒序 |
| `GET /api/v1/me/projects/{id}/review-tasks` | `[TaskSummary]` 倒序；`TaskSummary = TaskView + {reportFileName, expertGroupName, requestedByName, issueCounts:{tableA, tableB, pending}}` |
| `GET /api/v1/me/expert-groups` | 已启用的专家包：`[{id, code, displayName, description, type, tags, quickQuestions, leadAgent, members:[{id, name, profession, description, avatarUrl, lead}]}]`；`avatarUrl` 为下一行接口的相对路径，没有头像时为 null。 |
| `GET /api/v1/me/expert-groups/{id}/members/{memberId}/avatar` | 返回头像字节。只认库里 `members[].avatar` 登记的相对路径，解析真实路径后必须在包目录内；只允许 png/jpg/jpeg/webp/gif（按扩展名和文件头判定），≤2MB；响应带 `X-Content-Type-Options: nosniff`、`Cache-Control: private, max-age=3600`。包未启用或成员不存在 404。 |
| `POST /api/v1/me/review-tasks` | M1 已有；改为：专家包必须 `enabled`（否则 404）；模型取包的 `model_id`，为空时回退 M1 规则。 |
| `GET /api/v1/me/review-tasks/{id}` | M1 已有；`TaskDetail` 增加 `reportFileName, expertGroupName, projectName`。成员进度只列 `TEAM_CREATED` 里实际建队的成员。 |
| `PUT /api/v1/me/review-tasks/{id}/issues/{issueId}` | 人工确认：`{reviewStatus: "PENDING"|"ACCEPTED"|"REJECTED"|"EDITED", description?, suggestion?}`。`EDITED` 时 `description`、`suggestion` 至少给一个，各 ≤300 字，覆盖原值；其余状态不允许带这两个字段。只允许状态为 SUCCEEDED 或 TIMED_OUT 的任务。`issueId` 不属于该任务 404。返回更新后的问题。写审计日志；项目版本号加 1。 |
| `GET /api/v1/me/review-tasks/{id}/issues` | M1 已有；问题条目带 `id, reviewStatus`。 |
| `GET /api/v1/me/review-tasks/{id}/export?type=issues|annotated` | M1 已有；导出不含 REJECTED，EDITED 用修改后的文字（M1 已实现，确认即可）。 |

## 4 客户端页面（spirit-desktop）
- **项目管理** `/projects`：本人参与的项目卡片列表（名称、建设单位、类型、状态、我的角色、报告数、任务数、最近活动）；空状态说明「项目由管理员在后台创建并添加你为成员」。
- **项目详情** `/projects/:id`：基本信息与成员；「报告」列表（上传 docx 按钮，≤50MB，上传中进度、解析失败显示原因）；「审核记录」列表（状态标签、专家组、档位、发起人、用时、问题数，点进任务页）；「发起审核」按钮。
- **发起审核**（对话框）：①选报告（或在此上传）；②选专家组（卡片，显示头像组和简介）；③选档位：快速（约 30 分钟内）、标准（约 60 分钟内，默认）、深度（约 90 分钟内），各一句话说明；④知识库一栏先显示「知识库将在后续版本开放」不可选。提交后进入任务页。
- **审核任务** `/review-tasks/:id`：顶部报告名、专家组、档位、状态、已用时间、取消按钮（QUEUED/RUNNING 时）；进行中每 3 秒拉 `events?after=` 和任务详情，结束后停止轮询；成员进度（头像、名字、状态、已回传批次和行数）；主理人消息时间线；结束后显示结果：页签「校核表（A）」「审核表（B）」，列出编号、位置、原文摘录、类型/维度、问题描述、严重程度或判定、修改建议、确认状态；每行「采纳」「驳回」「修改」（对话框改描述和建议）及「撤销」；可按确认状态筛选；底部结论与覆盖说明；导出按钮「问题清单（Word）」「原文批注（Word）」，带登录令牌下载并另存为。失败、超时、取消显示原因和下一步说明。
- **专家组** `/experts`：页签「专家团」「专家」（按 `type` 分），卡片显示头像、名称、简介、标签、成员数；点开抽屉看成员列表（头像、名字、职业、简介）和快捷问题。
- 窗口回到前台时查一次 `/me/version`，变了刷新当前页数据。
- 所有文案给不懂技术的环评人员看，不出现 taskToken、worker、HTTP 等字样。

## 5 后台页面（spirit-web）
- 新菜单「专家组管理」：表格列出显示名、编码、类型、成员数、脚本数、所用模型、启用开关、导入时间；「导入专家包」对话框（选 zip、上传、展示解析出的成员和脚本清单，提示「专家包里的脚本会在服务器上运行，请确认来源可信」，确认后启用）；「编辑」对话框（显示名、简介、模型下拉、启用）；「测试」按钮展示逐项检查结果。

## 6 不做
- 删除专家包、专家包版本管理、成员级参数（V1 不需要）。
- 按 VIEWER/EDITOR 区分上传与确认权限（M4 统一做权限）。
- 知识库选择（M3）。
