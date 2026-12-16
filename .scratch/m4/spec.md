# M4 规格：项目权限、工作台、系统概览与日志

范围按计划 M4：项目权限覆盖、工作台统计、系统概览、操作/模型调用/异常日志。工作台问答依赖知识库检索（`kb_search`），放到 M3 一起做。

## 1 项目权限（server）

项目成员角色 `AccessRole`：
- `VIEWER`：只读。可看项目、报告列表、审核记录、任务详情、事件、问题、导出 Word。
- `EDITOR`、`OWNER`：只读权限之外，还可以上传报告、发起审核、取消审核、确认问题（采纳、驳回、修改、撤销）。V1 两者相同；成员增删仍只在后台由管理员做。
- 非成员：项目、报告、任务、结果、导出、事件一律 404（已有，保持）。
- 成员但 `VIEWER` 调写接口：403 `{code:"project_permission_denied", message:"你在这个项目里只有查看权限，如需修改请联系项目负责人或管理员"}`（复用 `ErrorCode.PROJECT_PERMISSION_DENIED`）。判断顺序：先 404（非成员），再 403。
- 写接口清单：`POST /me/projects/{id}/reports`、`POST /me/review-tasks`、`POST /me/review-tasks/{id}/cancel`、`PUT /me/review-tasks/{id}/issues/{issueId}`。以后新增的写接口同样用一个统一的方法校验（例如 `ReportService.requireEditor(projectId, userId)`），不要各处手写。
- 项目状态为 `ARCHIVED` 时，所有成员都只读：写接口 409 `{code:"project_archived", message:"项目已归档，只能查看"}`。
- `TaskDetail` 增加 `accessRole`、`projectStatus`（客户端据此隐藏写按钮）；`GET /me/projects/{id}` 已有 `accessRole`、`status`。
- 测试：VIEWER、EDITOR、OWNER、非成员、已归档项目对四个写接口各一组；VIEWER 读接口和导出可用。

## 2 工作台（server + desktop）

`GET /api/v1/me/workbench`（只统计本人是成员的项目，含 VIEWER）：
```
{
  stats: {
    running,            // 状态 QUEUED/RUNNING 的任务数
    succeeded,          // 状态 SUCCEEDED 的任务总数
    succeededThisWeek,  // 近 7 天（finished_at >= now-7d）完成的任务数
    pendingIssues,      // SUCCEEDED/TIMED_OUT 任务里 review_status=PENDING 的问题数
    monthTasks,         // 本月（Asia/Shanghai 自然月）发起的任务数
    lastMonthTasks      // 上月发起的任务数
  },
  recentTasks: [TaskSummary + projectName]   // 最近 10 条，按 created_at 倒序；TaskSummary 同 /me/projects/{id}/review-tasks
}
```
客户端工作台（`spirit-desktop/src/views/WorkbenchView.vue`，按效果图左半）：
- 顶部问候「你好，{显示名}！」与副标题保持现状。
- 四张统计卡：进行中任务（running）、已完成（succeeded，小字「近 7 天 +N」）、待处理问题（pendingIssues）、本月审核量（monthTasks，小字「上月 N」）。
- 下方原问答区改为两个页签：「最近审核」（recentTasks 列表：项目名、报告名、专家组、状态标签、发起时间、问题数/待确认数，点行进任务页；空状态引导去项目管理发起审核）和「问答」（保留现有助手形象和文案，输入框禁用，提示「问答将在知识库开放后提供」；三个快捷问题按钮：点「检查本项目的环评报告是否存在合规问题」跳到项目管理，其余两个同样禁用）。
- 窗口回到前台时按 `/me/version` 刷新（沿用 `useForegroundRefresh`）。

## 3 系统概览（server + web）

`GET /api/v1/admin/overview?days=7|30`（默认 30，其他值 400）：
```
{
  days,
  tasks:   { total, previous, daily: [{date:"2026-12-01", value}] },          // 期间内发起的审核任务数；previous 为上一个等长期间
  tokens:  { total, previous, daily: [...] },                                 // 模型调用 input+output tokens
  latency: { averageMs, previousAverageMs, daily: [{date, value}] }           // 模型调用平均耗时，无调用的天 value=null
}
```
`daily` 按 Asia/Shanghai 日期，补齐无数据的天（tasks/tokens 为 0）。

后台（`spirit-web`，按效果图右半）：
- 「项目管理」页表格下方加「系统概览」卡片：右上角「近 7 天 / 近 30 天」下拉；三张指标卡：审核任务数（柱状迷你图）、API 调用消耗（单位：万 tokens，折线迷你图）、平均响应时间（单位：秒，折线迷你图），每张显示较上一期间的涨跌百分比（上一期间为 0 时不显示百分比）。迷你图用 SVG 手画，不引入图表库。
- 再下方「快捷入口」三张卡：知识库管理（M3 前置灰，文案「即将开放」）、专家组管理（跳 `/experts`）、大模型配置（跳 `/models`）。

## 4 日志（server + web）

### 4.1 模型调用日志
`GET /api/v1/admin/model-calls?from&to&userId&modelId&success&page&size`（分页同 `/admin/audit`，`PageResult`）：
每行 `{id, createdAt, userId, userName, projectId, projectName, taskId, reportFileName, memberId, modelId, modelName, inputTokens, outputTokens, elapsedMs, success, error}`，按 id 倒序。

### 4.2 异常日志（Flyway V4）
新表 `sp_error_log`：`id BIGINT PK AUTO_INCREMENT, created_at DATETIME(6), source VARCHAR(16)`（`REQUEST`/`TASK`）`, path VARCHAR(255) NULL, method VARCHAR(16) NULL, user_id BIGINT NULL, task_id BIGINT NULL, error_code VARCHAR(64), message VARCHAR(1000)`，索引 `(created_at)`。不加外键（用户或任务删除后日志保留）。
- `REQUEST`：`GlobalExceptionHandler` 里落到 500 的未预期异常写一条（message 取异常类名 + 截断的 message，不写堆栈、请求体、请求头、令牌）。写日志失败只打应用日志，不影响原响应。
- `TASK`：审核任务以 FAILED 或 TIMED_OUT 结束时写一条（error_code 为任务 error 或 `timed_out`）。
- `GET /api/v1/admin/error-logs?from&to&source&page&size`，行字段同表并带 `userName`。
- 不做保留期清理（shortcut，记入遗留）。

### 4.3 后台页面
- 菜单「操作日志」改名「系统日志」（路由仍 `/audit`，或改 `/logs` 并把 `/audit` 重定向过去），页面三个页签：操作日志（现有内容不变）、模型调用（表格加时间范围、模型、成功/失败筛选；tokens 千分位；耗时秒）、异常日志（时间范围、来源筛选；消息过长省略加悬浮全文）。

## 5 不做
- 工作台问答（M3）；后台「项目统计」页签；项目列表按审核状态派生的状态标签。
- 项目负责人在客户端管理成员；VIEWER 之外更细的权限项。
- 日志导出、保留期清理。

## 6 验收
- server：`./mvnw verify` 全过；新增测试覆盖第 1 节矩阵、工作台统计口径、overview 补齐与上一期间、两个日志接口的筛选和分页、500 时写入异常日志且响应仍为 `{code:"internal_error"}`、任务失败写入异常日志、非 ADMIN 调后台接口 403。
- 前端：`pnpm --filter @spirit/desktop|@spirit/web typecheck|test|build` 全过；新页面有 fetch mock 测试；VIEWER 看不到上传、发起、取消、确认按钮。
- 联调：用真实后端走一遍 VIEWER/EDITOR 账号、工作台、概览、三个日志页签。
