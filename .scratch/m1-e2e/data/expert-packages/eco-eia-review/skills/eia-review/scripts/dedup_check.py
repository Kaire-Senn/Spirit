#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
dedup_check.py —— 双轨道意见表去重预检（eia-review 第 4.5 步辅助工具）

用途：把轨道A《校核意见表》与轨道B《审核意见表》并排对撞，
      输出"疑似跨表重复行对"与"表内疑似重复行"，供人工按 references/dedup_rules.md 仲裁。

判据：以**实体共现**为主（标准号/导则号共享权重最高），文本二元组与数值重合为辅。
      纯文本相似度对短中文句效果差，故不作为主判据。

说明：本工具只做**候选提示**，不做归属判定。判定必须由人/模型按仲裁三问完成。

用法：
    python dedup_check.py 校核表.md 审核表.md -o 去重预检.md
    python dedup_check.py 校核表.md 审核表.md --threshold 0.30 --top 3
    python dedup_check.py 校核表.md --self            # 只查表内重复

输入：markdown 文件，取其中第一个表格（表头 + 分隔行 + 数据行）。
"""

import argparse
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- 实体识别

# 标准/导则号：GB 18597-2023、HJ 2.2-2018、GB/T 14848-2017、DB33/2146-2018
# 注意：编号位数不定（GB 18597 为 5 位），用 \d+ 而非定长
STD_RE = re.compile(
    # 注意②：不能用 \b——Python 的 \w 含汉字，"被GB18597" 两侧都算词字符，无边界会漏检。
    # 用 lookbehind 排除前接字母/数字即可。
    r"(?<![A-Za-z0-9])(?:GB|HJ|DB|CJ|SL|NY|JT|YS|GBZ)(?:/[A-Z]{1,2})?[\s/]*\d+(?:[.\-/]\d+)*",
    re.I,
)
# 污染物与特征因子
POLLUTANT_RE = re.compile(
    r"VOCs?|TVOC|非甲烷总烃|NMHC|COD(?:cr|Cr|Mn)?|BOD5?|氨氮|总氮|总磷|NOx|NO2|SO2|"
    r"PM10|PM2\.5|TSP|臭气浓度|二噁英|苯并\[a\]芘|氯化氢|硫酸雾|铬酸雾|氟化物|氰化物|"
    r"总铬|六价铬|铅|镉|汞|砷|镍|铜|锌|二甲苯|甲苯|甲醛|颗粒物",
    re.I,
)
# 敏感点/保护目标名称：李家村、XX小区、实验小学、中心卫生院……
# 不能用"前缀贪婪匹配"——会把上下文一起吞进来（"敏感点预测李家村" ≠ "南180m的李家村"），
# 导致同一地点在两表中抽出的名称不同、对不上。改为从后缀往前回溯取连续汉字，再剥上下文词。
SENSITIVE_SUFFIXES = (
    "自然村", "村民", "村", "小区", "社区", "学校", "小学", "中学", "幼儿园",
    "医院", "卫生院", "疗养院", "敬老院", "居委会", "街道办",
)
# 剥离用：名称前部常见的黏附上下文
CONTEXT_STOP = (
    "敏感点", "保护目标", "环境保护目标", "厂界", "东南", "东北", "西南", "西北",
    "东侧", "西侧", "南侧", "北侧", "距离", "方位", "预测", "达标", "判断", "户数",
    "人数", "居民", "位于", "评价", "范围", "该", "缺", "与", "及", "的", "了",
    "在", "距", "约", "至", "侧", "旁", "共", "有", "为", "其", "中", "内", "外",
)

# 位置标记
POS_RE = re.compile(r"[Pp]\s*\d+|第\s*\d+\s*[章节]")
# 数值（含带单位）
NUM_RE = re.compile(r"\d+(?:\.\d+)?")

# 领域术语：共享越多越可能是同一件事的不同表述
DOMAIN_TERMS = [
    "敏感点", "保护目标", "源强", "产污系数", "物料衡算", "物料平衡", "水平衡",
    "排气筒", "去除效率", "治理效率", "去除率", "效率", "浓度", "总量", "总量控制",
    "替代削减", "排污权", "暂存间", "危废", "危险废物", "废物代码", "防渗", "分区防渗",
    "监测计划", "监测频次", "自行监测", "三同时", "环保投资", "防护距离", "卫生防护距离",
    "背景浓度", "叠加", "达标", "超标", "评价等级", "评价范围", "预测", "估算模型",
    "隔声", "降噪", "减振", "事故池", "应急池", "围堰", "应急预案", "风险潜势",
    "非正常工况", "活性炭", "布袋除尘", "接管", "污水处理厂", "生态保护红线",
    "基本农田", "饮用水源", "规划环评", "三线一单", "产业结构", "公众参与",
    "竣工验收", "排污许可", "臭气浓度", "无组织",
]

# 对撞时忽略的高频虚词（连续两个都命中则丢弃该二元组）
STOP_CHARS = set("的了和与在是有未不无对为及或等其该本报告建设")

# 实体权重：标准号共享 = 同一条依据，最强信号；敏感点名共享次之。
# 位置权重刻意压到最低——同一页出现两个不同问题很常见，位置相同不等于问题相同。
ENTITY_WEIGHTS = {"标准号": 1.0, "敏感点名": 0.85, "污染物": 0.7, "位置": 0.2}


def read_table(path):
    """读取 markdown 文件中的第一个表格，返回 (表头, 数据行)"""
    with open(path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()

    rows, header, in_table = [], None, False
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            if in_table:
                break
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if not in_table:
            header, in_table = cells, True
            continue
        if cells and all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue  # 分隔行
        rows.append(cells)
    return header or [], rows


def norm(text):
    return re.sub(r"\s+", "", str(text))


def find_sensitive(t):
    """从后缀往前回溯取连续汉字，再逐步剥离上下文词，得到干净的地点名"""
    names = set()
    for suf in SENSITIVE_SUFFIXES:
        start = 0
        while True:
            k = t.find(suf, start)
            if k < 0:
                break
            start = k + 1
            i = k
            while i > 0 and "\u4e00" <= t[i - 1] <= "\u9fa5":
                i -= 1
            core = t[i:k]
            if not core or len(core) > 8:
                continue
            changed = True
            while changed:
                changed = False
                for w in CONTEXT_STOP:
                    if core.startswith(w) and len(core) > len(w):
                        core = core[len(w):]
                        changed = True
            if core:
                names.add(core + suf)
    return names


def entities(text):
    """抽取强实体集合，用于跨表对撞（先压缩空白，保证"XX 村"与"XX村"同形）"""
    t = norm(text)
    return {
        "标准号": set(x.upper() for x in STD_RE.findall(t)),
        "敏感点名": find_sensitive(t),
        "污染物": set(x.upper() for x in POLLUTANT_RE.findall(t)),
        "位置": set(POS_RE.findall(t)),
    }




def domain_terms(text):
    t = norm(text)
    return {w for w in DOMAIN_TERMS if w in t}


def numbers(text):
    return set(NUM_RE.findall(norm(text)))


def bigrams(text):
    t = norm(text)
    grams = set()
    for i in range(len(t) - 1):
        a, b = t[i], t[i + 1]
        if a in STOP_CHARS and b in STOP_CHARS:
            continue
        grams.add(a + b)
    grams.update(re.findall(r"[A-Za-z]{2,}", t))
    return grams


def similarity(r1, r2):
    """
    返回 (综合相似度, 命中理由)。
    组成：0.45 实体/术语共现（主判据） + 0.30 数值重合 + 0.25 文本二元组
    """
    e1, e2 = entities(r1), entities(r2)
    hit_weights, reasons = [], []
    for kind, w in ENTITY_WEIGHTS.items():
        shared = e1[kind] & e2[kind]
        if shared:
            hit_weights.append(w)
            reasons.append(f"{kind}相同({'/'.join(sorted(shared)[:2])})")

    # 领域术语共现：≥2 个给 0.5，1 个给 0.25
    shared_terms = domain_terms(r1) & domain_terms(r2)
    if len(shared_terms) >= 2:
        hit_weights.append(0.5)
        reasons.append(f"术语共现({'/'.join(sorted(shared_terms)[:3])})")
    elif len(shared_terms) == 1:
        hit_weights.append(0.25)
        reasons.append(f"术语共现({next(iter(shared_terms))})")

    ent_score = min(1.0, sum(hit_weights)) if hit_weights else 0.0

    g1, g2 = bigrams(r1), bigrams(r2)
    jac = len(g1 & g2) / len(g1 | g2) if (g1 | g2) else 0.0

    n1, n2 = numbers(r1), numbers(r2)
    num = len(n1 & n2) / len(n1 | n2) if (n1 | n2) else 0.0

    score = 0.45 * ent_score + 0.30 * num + 0.25 * jac
    return score, "；".join(reasons) if reasons else "文本/数值相近"


# ---------------------------------------------------------------- 列定位

def col_index(header, *keywords, default=None):
    for i, h in enumerate(header):
        for k in keywords:
            if k in h:
                return i
    return default


# 参与判重的列（含这些关键词）；依据/修改意见/判定等列噪声大，排除
TEXT_COL_KEYS = ("位置", "页码", "问题类型", "审核维度", "审核要点", "问题描述",
                 "问题详情", "问题", "原文", "现状", "核查要点")
EXCLUDE_COL_KEYS = ("序号", "依据", "修改建议", "修改意见", "判定", "严重程度", "紧迫度")


def locate(header):
    """返回 (序号列, 参与判重的列索引列表)"""
    idx_no = col_index(header, "序号", default=0)
    cols = [i for i, h in enumerate(header)
            if any(k in h for k in TEXT_COL_KEYS)
            and not any(k in h for k in EXCLUDE_COL_KEYS)]
    if not cols:
        cols = [i for i in range(len(header))
                if not any(k in header[i] for k in EXCLUDE_COL_KEYS)]
    return idx_no, cols


def row_text(row, cols):
    parts = [row[i] for i in cols if i < len(row)]
    return " ".join(parts) if parts else " ".join(row)


def row_id(row, idx_no, prefix, fallback):
    if idx_no is not None and idx_no < len(row):
        v = norm(row[idx_no])
        if v and v not in ("-", "—", ""):
            return f"{prefix}-{v}"
    return f"{prefix}-{fallback}"


# ---------------------------------------------------------------- 主流程

def scan_self(header, rows, prefix, title, threshold):
    """表内重复扫描"""
    idx_no, cols = locate(header)
    hits = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            s, why = similarity(row_text(rows[i], cols), row_text(rows[j], cols))
            if s >= threshold:
                hits.append((s, row_id(rows[i], idx_no, prefix, i + 1),
                             row_id(rows[j], idx_no, prefix, j + 1), why))
    out = [f"\n## {title}\n"]
    if not hits:
        out.append("未发现疑似重复行。\n")
    else:
        out.append(f"发现 **{len(hits)}** 对疑似表内重复：\n")
        out.append("| 相似度 | 行A | 行B | 命中理由 | 处理建议 |")
        out.append("|--------|-----|-----|----------|----------|")
        for s, a, b, why in sorted(hits, key=lambda x: -x[0])[:50]:
            out.append(f"| {s:.2f} | {a} | {b} | {why} | "
                       f"判为同一问题 → 按合并规则第1、2条合并为一行（位置列写「多处」）；"
                       f"判为不同问题 → 不合并 |")
        out.append("")
    return out, hits


def manual_checklist_section(has_b):
    """
    人工必查清单：词法判据抓不到"同一问题的文本层与技术层表述"
    （如 A「XX村未列入保护目标表」 vs B「XX村缺预测值与达标判断」），
    必须靠人按灰色区仲裁表逐类过一遍。
    """
    items = [
        ("标准/导则版本过期", "A 必记；B 仅在换版会改变技术结论时记"),
        ("引用已废止法律", "B 独占，A 不记"),
        ("数据前后矛盾", "A 必记；B 仅在错误源于核算方法时记"),
        ("敏感点遗漏", "两表各一条：A 记名单/距离，B 记预测/达标"),
        ("监测计划", "两表各一条：A 记填写完整性，B 记频次合规"),
        ("图表缺失", "A 记编号与引用，B 记技术性缺失"),
        ("治理效率与浓度不自洽", "两表各一条：A 记验算，B 记可行性"),
        ("三同时表与前文不对应", "A 记条目，B 记处理能力匹配"),
        ("危废属性与代码", "A 记录入，B 记属性鉴别"),
        ("排气筒高度", "A 记一致，B 记达标"),
        ("总量数据", "A 记一致，B 记指标来源"),
        ("章节问题", "A 记缺章，B 记有壳无肉"),
        ("报告类型判定错误", "B 独占，A 不记"),
        ("结论与数据矛盾", "B 独占，A 不记"),
        ("错别字/病句/单位/格式", "A 独占，B 不记"),
    ]
    out = ["\n## 四、人工必查（灰色区仲裁表，逐类过一遍）\n"]
    out.append("> 上表以实体共现为主，可捕获大部分**显性重复**；")
    out.append("> 语义层面的重复（同一件事的文本层说法与技术层说法）抓不到，须逐类人工确认。\n")
    out.append("| # | 灰色区问题 | 归属规则 | 已核对 |")
    out.append("|---|-----------|----------|--------|")
    for i, (name, rule) in enumerate(items, 1):
        out.append(f"| {i} | {name} | {rule} | ☐ |")
    if not has_b:
        out.append("\n> 本次未传入轨道B 表，仅做了表内扫描。\n")
    return out


def main():
    ap = argparse.ArgumentParser(description="双轨道意见表去重预检")
    ap.add_argument("track_a", help="轨道A 校核意见表 markdown 文件")
    ap.add_argument("track_b", nargs="?", help="轨道B 审核意见表 markdown 文件")
    ap.add_argument("-o", "--output", help="输出报告路径；不指定则输出到终端")
    ap.add_argument("--threshold", type=float, default=0.22,
                    help="疑似重复的综合相似度阈值，默认 0.22（宁可多报，由人工仲裁）")
    ap.add_argument("--top", type=int, default=3,
                    help="每行最多列出 N 个最相似的对照行，默认 3")
    ap.add_argument("--self", action="store_true", help="只检查表内重复，不做跨表对撞")
    args = ap.parse_args()

    ha, ra = read_table(args.track_a)
    if not ra:
        print(f"[错误] 未在 {args.track_a} 中读到表格数据行", file=sys.stderr)
        return 2

    hb = rb = None
    if args.track_b and not args.self:
        hb, rb = read_table(args.track_b)
        if not rb:
            print(f"[警告] 未在 {args.track_b} 中读到表格数据行，跳过跨表对撞", file=sys.stderr)
            hb = rb = None

    out = ["# 去重预检报告（第 4.5 步辅助）\n"]
    out.append("> 本工具只提示**疑似重复候选**，归属判定须按 `references/dedup_rules.md` 的仲裁三问人工完成。\n")
    out.append(f"- 轨道A 表行数：**{len(ra)}**"
               + (f"｜轨道B 表行数：**{len(rb)}**" if rb else "")
               + f"｜相似度阈值：**{args.threshold}**\n")

    block_a, hits_a = scan_self(ha, ra, "A", "一、轨道A 表内疑似重复", args.threshold)
    out += block_a

    total_hits = len(hits_a)
    if rb:
        block_b, hits_b = scan_self(hb, rb, "B", "二、轨道B 表内疑似重复", args.threshold)
        out += block_b
        total_hits += len(hits_b)

        ia_no, ia_cols = locate(ha)
        ib_no, ib_cols = locate(hb)

        cross = []
        for i, ra_row in enumerate(ra):
            ta = row_text(ra_row, ia_cols)
            scored = []
            for j, rb_row in enumerate(rb):
                tb = row_text(rb_row, ib_cols)
                s, why = similarity(ta, tb)
                if s >= args.threshold:
                    scored.append((s, j, why))
            scored.sort(key=lambda x: -x[0])
            for s, j, why in scored[:args.top]:
                cross.append((s, row_id(ra_row, ia_no, "A", i + 1),
                              row_id(rb[j], ib_no, "B", j + 1), why))

        total_rows = len(ra) + len(rb)
        out.append("\n## 三、跨表疑似重复（必须逐对仲裁）\n")
        if not cross:
            out.append("未发现跨表疑似重复，可进入计数校验。\n")
        else:
            out.append(f"发现 **{len(cross)}** 对疑似跨表重复。逐对按仲裁三问判定：\n")
            out.append("| 相似度 | 轨道A 行 | 轨道B 行 | 命中理由 | 处理 |")
            out.append("|--------|----------|----------|----------|------|")
            for s, a, b, why in sorted(cross, key=lambda x: -x[0])[:80]:
                out.append(
                    f"| {s:.2f} | {a} | {b} | {why} | "
                    f"整改动作相同 → 只留归属方；动作不同 → 两行都留，"
                    f"A 标「关联 {b}」、B 标「承 {a}」 |"
                )
            out.append("")
            out.append(
                "> 以上均为**候选**，不是结论。仲裁后应满足两条控制线：\n"
                ">\n"
                "> 1. **真实重复归零**——整改动作相同却两表都记的，必须合并为一行，只留归属方；\n"
                f"> 2. **关联对 ≤ 20%**——最终保留的跨表关联对（动作不同、互标编号）应 ≤ 总行数 20%，"
                f"即约 {total_rows * 0.2:.0f} 对。超出说明分家没做干净，回到仲裁表重判。\n"
            )
        total_hits += len(cross)

    out += manual_checklist_section(rb is not None)

    out.append("\n---\n")
    out.append(f"**候选合计 {total_hits} 对。下一步**：① 跨表对撞 ② 同表合并 ③ 空话过滤 ④ 计数校验"
               f"（统计数字 = 主表行数，分级小计之和 = 总行数）。\n")

    report = "\n".join(out)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"[完成] 去重预检报告已写入：{args.output}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
