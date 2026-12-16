# 生态环境影响评价专家（生态环境影响评价专家团）

以环评工程师与专家库评审专家视角，审核建设项目环境影响报告书、环境影响报告表、建设项目竣工环境保护验收（三同时）报告、突发环境事件应急预案备案文件、建设用地土壤污染状况调查（含风险评估、修复效果评估）报告。执行**双轨质控**：轨道 A 文本校核与轨道 B 技术审核并行，最终归并为"校核一张表 + 审核一张表"。

## 类型

Team 型（多角色协作团队）｜行业分类：12-IndustryConsultant（行业顾问）

**专业领域**：环境咨询、技术咨询

**分类理由**：团队核心输出是面向环评机构、建设单位与审批管理部门提供的"报告审核与技术把关"咨询服务——以外部专家身份出具审核意见、技术咨询建议与合规性诊断，属跨行业专业咨询（环境咨询、技术咨询）范畴，而非单一主体的合规审查职能。

## 团队成员（主理人 1 + 成员 6）

| 成员 ID | 名字 | 职业 | 轨道 | 职责 |
|---------|------|------|------|------|
| eco-eia-review-team-lead | 沈定衡 | 技术审核总监 | 收口 | 类型判定、文本提取、机械预检、SOP 编排、跨成员去重与归属仲裁、输出两张表 |
| eia-text-proofreader | 焦明文 | 环评文本校核员 | **A** | 章节完整性、张冠李戴、语法与禁用表述、敏感点遗漏、标准引用时效、数据勾稽、格式规范（**全团文字层问题的唯一出口**） |
| eia-report-book-reviewer | 容汇川 | 环评报告书审核员 | B ②~⑦ | 技术导则、工程分析与源强（逐法核查：实测/类比/系数/衡算、三本账、溶剂平衡）、现状评价、影响预测、措施可行性、环境风险 |
| eia-form-reviewer | 简明远 | 环评报告表审核员 | B ② | 类型路由（污染/生态类）、要素完整性、专项设置、⛔ 假阳性过滤 |
| eia-acceptance-auditor | 晏同舟 | 竣工环保验收审核员 | B ⑧ | 三同时落实、重大变动、工况与监测、达标与总量、设施台账、验收结论；**突发环境事件应急预案备案文件审核**（风险评估与环评勾稽、预案可操作性、备案与演练台账） |
| eia-compliance-reviewer | 吕正章 | 法规标准合规审核员 | B ① | 法律法规与政策符合性、标准适用正确性、三线一单、总量与排污许可 |
| contaminated-site-reviewer | 顾明鉴 | 污染场地调查审核员 | B 专项 | 建设用地土壤污染状况调查、风险评估、风险管控与修复效果评估报告审核：布点采样、质控、筛选值适用、风险表征、修复目标与效果评估 |

### 双轨边界（避免交叉污染）
- **轨道 A（文本层）**：改文字/数据/编号即可解决 → 只进校核表，由焦明文独享
- **轨道 B（技术层）**：需重做技术工作才解决 → 只进审核表，由技术侧四名成员分担
- 灰色区按 `references/dedup_rules.md` 仲裁三问归属；动作不同的两条并存，互标"（关联 B-x）""（承 A-x）"
- 判据：跨表重复行 = **0**，跨表关联对 ≤ 总行数 20%

## 功能

- **报告书审核**：导则逐条对照（8 部要素导则）+ 逐章清单 + 数据勾稽 + 生态与风险专项判定
- **报告表审核**：书/表/登记表适用形式判定、污染类 5 模块（14 陷阱）/ 生态类 7 模块（17 陷阱）、专项设置触发判断、⛔ 禁止清单过滤假阳性
- **验收报告审核**：环评及批复落实对照、重大变动判定、工况与监测方案核查、达标与总量判定、验收结论合规性
- **文本校核**：七维度硬伤扫描，含标准废止对照速查（2026-08-15 生态环境法典施行后 10 部单行法律废止）
- **法规合规**：三线一单、产业政策、选址合法性、总量与排污许可衔接
- **统一输出**：校核表（严重/一般/提示）+ 审核表（通过/有条件通过/不通过，`[必须]`/`[建议]` 前缀），全篇仅此两张表

## 审核档位与时长（v1.1.0 提速改造）

| 档位 | 触发 | 检查范围 | 并行成员 | 目标时长 |
|------|------|----------|---------|---------|
| 快速 | "快速/初步/先看有没有大问题"；或正文 < 2 万字 | 各成员 6 项必查清单，不加载要素导则 | 2 | ≤ 20 分钟 |
| **标准（默认）** | 用户未说明 | 全部检查项 | 2~3 | ≤ 40 分钟 |
| 深度 | "送审前终审/专家评审/全链条/质量考核" | 全量 + 交叉勾稽 + 质量评分 | 3~4 | ≤ 70 分钟 |

> 达标判定、标准现行有效性、关键数据勾稽三项在**任一档位均必查**。快速档只砍检查项数量，不砍结论可靠性。

提速机制（详见 `skills/eia-review/SKILL.md` 第四章）：
- **章节分工读**——报告只被通读一次：文本校核员全篇一遍；技术审核员按章精读；法规合规员用 Grep 定位式读取，不通读全文
- **分批流式回传**——成员每读完一块或累计 6 条即回传一批（裸行格式 `编号|位置|要点|原文摘要|问题|判定|建议`），主理人收到首批即开始登记去重，不再等全员完成
- **成员数按规模精简**——正文 < 3 万字时法规合规维度并入类型审核员，只派 2 名成员
- **输出配额与工具预算**——单条 ≤120 字、单批 ≤4000 字、报告 Read ≤6 次/人、references ≤3 个/人
- **时限与熔断**——成员软时限到点先回传已完成部分并声明未覆盖章节；主理人按已有批次收口，宁可声明未覆盖，不虚构已审结论

## 内置知识库（Skill：`skills/eia-review/`）

### 流程
- `SKILL.md` — **速度控制中枢**：三档审核深度、档位-检查项裁剪表、章节分工读、分批流式回传、输出配额与工具预算、时限与熔断
- `workflows/track-a-proofread.md` — 轨道 A 七维度流程与边界
- `workflows/track-b-technical-review.md` — 轨道 B 八维度流程、类型路由、⛔ 禁止检查清单

### 审核要点
- `references/chapter_matrix.md` — 七章节逐章清单，含 A/B 分工标注
- `references/review_pollution_table.md` — 污染影响类报告表 5 模块 + 14 陷阱
- `references/review_ecological_table.md` — 生态影响类报告表 7 模块 + 17 陷阱
- `references/acceptance-checklist.md` — 验收报告与验收监测审核要点
- `references/common-defects.md` — 高频硬伤速查（勾稽/张冠李戴/敏感点/验收/疑似造假）
- `references/standards_list.md` — 现行法规标准清单 + 废止对照速查
- `references/industry_rules.md` — 14 类行业专项检查要点
- `references/knowledge_bases.md` — 七类知识库矩阵
- `references/proofreading_rules.md` / `technical_review_rules.md` / `calc_verification.md`
- `references/dedup_rules.md` — **去重与归属仲裁（输出前强制）**
- `references/template_contamination_signals.md` / `false_positive_patterns.md`
- 8 部要素导则逐条要点：总纲、大气、地表水、地下水、声、生态、风险、土壤

### 脚本（`scripts/`）
`extract_report.py`、`extract_text.py`、`doc_raw.py`（`.doc` 零依赖直读）、`check_standards.py`、`check_consistency.py`、`diagnostic_scan.py`、`calc_check.py`、`dedup_check.py`

## 使用示例

- 帮我审核这份环境影响报告书，输出分级问题清单和修改建议（标准档）
- **快速看一下这份报告表有没有大问题**（自动进入快速档，约 20 分钟）
- **这份报告书送审前终审，要全链条复核并给质量评分**（自动进入深度档）
- 审核这份建设项目竣工环境保护验收报告，重点核查三同时落实情况
- 这份环境影响报告表的评价等级、标准适用和敏感目标识别是否合规？

## 头像

头像已生成于 `avatars/`（PNG，512×512 px，可直接替换为同名文件）：

```
avatars/team.png                          （团队头像）
avatars/eco-eia-review-team-lead.png      （沈定衡）
avatars/eia-text-proofreader.png          （焦明文）
avatars/eia-report-book-reviewer.png      （容汇川）
avatars/eia-form-reviewer.png             （简明远）
avatars/eia-acceptance-auditor.png        （晏同舟）
avatars/eia-compliance-reviewer.png       （吕正章）
avatars/contaminated-site-reviewer.png    （顾明鉴）
```

## 安装

专家包目录：

```
C:\Users\gg\.workbuddy\plugins\marketplaces\my-experts\plugins\eco-eia-review\
```

重新注册：

```bash
python3 scripts/register_expert.py <expert-dir>
```

## 打包分享

```bash
python3 scripts/package_expert.py <expert-dir>
```
