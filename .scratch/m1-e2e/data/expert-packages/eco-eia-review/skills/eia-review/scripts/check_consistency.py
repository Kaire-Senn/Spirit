#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
环评报告数据一致性与表述规范性辅助检查工具

对提取出的纯文本做**确定性**检查，输出可由人工或模型进一步判断的线索，
对应"校核维度二（术语/语法/表述）"与"维度五（数据逻辑一致性）"。

检查项:
  1. 禁用词与绝对化/模糊表述
  2. 常见错别字与异形词
  3. 计量单位误用
  4. 图表编号重复/跳号
  5. 同名指标的多处取值汇总（用于判断是否前后矛盾）
  6. 关键实体（项目名称/建设单位）提取与拼写一致性

用法:
    python check_consistency.py <文件或目录> [-o 输出文件] [--json] [--top N]

示例:
    python check_consistency.py ./eia_extract/chapters -o 一致性检查.md --top 40
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- 规则表

BANNED_WORDS = {
    "绝对安全": "绝对化表述，应改为量化说明",
    "完全无影响": "绝对化表述，应改为量化说明",
    "不会产生任何污染": "绝对化表述，应改为量化说明",
    "零排放": "需核实是否成立，通常应写明具体去向",
    "零污染": "绝对化表述",
    "彻底解决": "绝对化表述",
    "完全达标": "需附监测/预测数据",
    "大概": "模糊表述，需量化",
    "差不多": "模糊表述，需量化",
    "应该能达标": "模糊表述，需给出预测值",
    "基本上": "模糊表述，需量化",
    "可能不会有": "模糊表述，需给出预测值",
    "影响较小": "模糊表述，需给出量化结果",
    "影响不大": "模糊表述，需给出量化结果",
}

TYPO_MAP = {
    "躁声": "噪声", "躁音": "噪音",
    "厂届": "厂界", "场届": "场界",
    "环镜": "环境", "环竟": "环境",
    "达表": "达标", "达村": "达标",
    "排方": "排放", "排坟": "排放",
    "污梁": "污染", "污柒": "污染",
    "危废库": "危废暂存间（建议统一术语）",
    "活性碳": "活性炭",
    "氨氮": "氨氮（正确）",
}

UNIT_ERRORS = [
    (re.compile(r"\d\s*mg\s*/\s*m\s*2(?!\s*[)）])"), "mg/m²", "面积单位用于浓度，应为 mg/m³"),
    (re.compile(r"\d\s*mg\s*/\s*Nm\s*3"), "mg/Nm3", "应为 mg/m³（标态）并注明标态"),
    (re.compile(r"\d\s*dB(?!\s*\(A\))"), "dB", "噪声评价应使用 dB(A)"),
    (re.compile(r"\d\s*mg\s*/\s*L\s*/\s*d"), "mg/L/d", "单位层级混乱"),
    (re.compile(r"PM\s*2\.5(?!\s*$)"), "PM2.5", "建议统一写作 PM₂₅ 或 PM2.5（下标）"),
    (re.compile(r"\d\s*m\s*3\s*/\s*d"), "m3/d", "应写作 m³/d"),
    (re.compile(r"\d\s*ug\s*/\s*m\s*3"), "ug/m3", "应写作 μg/m³"),
]

FIG_RE = re.compile(r"图\s*(\d{1,2})\s*[-—–.]\s*(\d{1,2})")
TAB_RE = re.compile(r"表\s*(\d{1,2})\s*[-—–.]\s*(\d{1,2})")

# 指标名 + 数值 + 单位
METRIC_RE = re.compile(
    r"(?P<label>[一-龥A-Za-z]{2,10}?)"
    r"(?:浓度|距离|排放量|产生量|面积|投资|产能|规模|高度|内径|效率|限值|标准|总量|水量|风量)?"
    r"[^0-9]{0,6}"
    r"(?P<val>\d+(?:\.\d+)?)"
    r"\s*(?P<unit>"
    r"μg/m³|ug/m3|mg/m³|mg/m3|mg/L|mg/l|dB\(A\)|dB|m³/d|m3/d|m³/a|t/a|万t/a|万m³/a|"
    r"km|km²|hm²|m²|m³|m|万元|亿元|%|人|户"
    r")"
)

ENTITY_PATTERNS = {
    "项目名称": re.compile(r"项目名称\s*[:：]\s*(.+)"),
    "建设单位": re.compile(r"(?:建设单位|建设单\s*位)\s*[:：]\s*(.+)"),
    "建设地点": re.compile(r"建设地点\s*[:：]\s*(.+)"),
    "评价单位": re.compile(r"(?:评价单位|编制单位)\s*[:：]\s*(.+)"),
}

STOP_LABELS = set("的一是不了在有个我们你们他们这那上下中前后左右内外与和或者如果因为所以对于关于以及")


def iter_files(path: str):
    """扫描目录下的文本文件；若存在 chapters/ 子目录则只扫描它，避免与全文重复计数。"""
    if os.path.isfile(path):
        yield path
        return
    if os.path.isdir(path):
        chap = os.path.join(path, "chapters")
        if os.path.isdir(chap) and any(
            f.lower().endswith((".txt", ".md")) for f in os.listdir(chap)
        ):
            path = chap
    for root, _, files in os.walk(path):
        for name in sorted(files):
            if name.lower().endswith((".txt", ".md")):
                yield os.path.join(root, name)


def check_text(text: str, source: str):
    issues = []
    metrics: dict[str, list] = defaultdict(list)
    entities: dict[str, list] = defaultdict(list)
    figs: dict[str, list] = defaultdict(list)
    tabs: dict[str, list] = defaultdict(list)

    for i, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue

        for word, why in BANNED_WORDS.items():
            if word in line:
                issues.append({"level": "一般", "type": "禁用表述", "line": i,
                               "raw": word, "message": why, "source": source})

        for bad, good in TYPO_MAP.items():
            if bad in line and good != f"{bad}（正确）":
                issues.append({"level": "一般", "type": "疑似错别字", "line": i,
                               "raw": bad, "message": f"建议改为「{good}」", "source": source})

        for rx, name, why in UNIT_ERRORS:
            if rx.search(line):
                issues.append({"level": "一般", "type": "单位误用", "line": i,
                               "raw": name, "message": why, "source": source})

        for m in FIG_RE.finditer(line):
            figs[m.group(1)].append((m.group(0), i))
        for m in TAB_RE.finditer(line):
            tabs[m.group(1)].append((m.group(0), i))

        for key, rx in ENTITY_PATTERNS.items():
            m = rx.search(line)
            if m:
                val = m.group(1).strip().strip("。;；")
                if 1 <= len(val) <= 60:
                    entities[key].append((val, i))

        for m in METRIC_RE.finditer(line):
            label = m.group("label")
            if label in STOP_LABELS or len(label) < 2:
                continue
            metrics[label].append({
                "value": f"{m.group('val')}{m.group('unit')}",
                "line": i, "source": source,
                "context": line[:80],
            })

    # 图表编号重复/跳号
    for kind, store in (("图", figs), ("表", tabs)):
        for chap, items in sorted(store.items()):
            seq = []
            for txt, ln in items:
                n = re.search(r"(\d{1,2})$", txt)
                if n:
                    seq.append((int(n.group(1)), txt, ln))
            nums = [s[0] for s in seq]
            dup = [n for n in set(nums) if nums.count(n) > 1]
            if dup:
                issues.append({"level": "提示", "type": "编号重复", "line": seq[0][2],
                               "raw": f"{kind}{chap}-" + ",".join(map(str, sorted(dup))),
                               "message": f"第 {chap} 章存在重复编号", "source": source})
            if nums and len(nums) == len(set(nums)):
                expected = list(range(min(nums), max(nums) + 1))
                miss = [n for n in expected if n not in nums]
                if miss:
                    issues.append({"level": "提示", "type": "编号跳号", "line": seq[0][2],
                                   "raw": f"{kind}{chap}-" + ",".join(map(str, miss)),
                                   "message": f"第 {chap} 章编号缺失 {miss}，请核对", "source": source})

    # 实体不一致
    for key, vals in entities.items():
        uniq = {}
        for v, ln in vals:
            uniq.setdefault(v, []).append(ln)
        if len(uniq) > 1:
            detail = "；".join(f"「{v}」(第{ln[0]}行等{len(ln)}处)" for v, ln in uniq.items())
            issues.append({"level": "严重", "type": "实体名称不一致", "line": vals[0][1],
                           "raw": key, "message": f"全文出现多种写法：{detail}", "source": source})

    return issues, metrics, entities


def render(issues, metrics, top_n):
    order = {"严重": 0, "一般": 1, "提示": 2}
    issues = sorted(issues, key=lambda x: (order.get(x["level"], 9), x["source"], x["line"]))
    out = ["# 数据一致性与表述规范性检查", ""]

    counts = {lv: sum(1 for i in issues if i["level"] == lv) for lv in ("严重", "一般", "提示")}
    out.append(f"共发现 **{len(issues)}** 处线索：严重 {counts['严重']} 项、一般 {counts['一般']} 项、提示 {counts['提示']} 项。")
    out.append("")

    if issues:
        out.append("## 一、问题清单")
        out.append("")
        out.append("| 严重程度 | 类型 | 原文 | 位置 | 说明 |")
        out.append("|---|---|---|---|---|")
        for it in issues:
            raw = str(it["raw"]).replace("|", "\\|")
            out.append(f"| {it['level']} | {it['type']} | `{raw}` | "
                       f"{os.path.basename(it['source'])}:{it['line']} | {it['message']} |")
        out.append("")

    multi = {k: v for k, v in metrics.items()
             if len({m["value"] for m in v}) > 1 and len(v) >= 2}
    ranked = sorted(multi.items(), key=lambda kv: -len(kv[1]))[:top_n]
    if ranked:
        out.append("## 二、同名指标多处取值（判断是否前后矛盾）")
        out.append("")
        out.append("同一关键词在文中出现多个不同数值，需人工核实是否为不同对象，还是前后矛盾。")
        out.append("")
        out.append("| 关键词 | 取值 | 出现次数 | 首次位置 |")
        out.append("|---|---|---|---|")
        for label, items in ranked:
            vals = sorted({m["value"] for m in items})
            first = f"{os.path.basename(items[0]['source'])}:{items[0]['line']}"
            shown = "、".join(vals[:8]) + ("…" if len(vals) > 8 else "")
            out.append(f"| {label} | {shown} | {len(vals)} | {first} |")
        out.append("")

    out.append("> 本结果由脚本机械扫描生成，存在误报。数值类线索需结合上下文判断，不得直接作为结论。")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="环评报告一致性与表述规范性检查")
    ap.add_argument("path", help="文本文件或目录（.txt/.md）")
    ap.add_argument("-o", "--output", help="输出 Markdown 文件路径")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出")
    ap.add_argument("--top", type=int, default=30, help="指标汇总表最多显示条数（默认 30）")
    args = ap.parse_args()

    if not os.path.exists(args.path):
        print(f"[错误] 路径不存在: {args.path}", file=sys.stderr)
        return 2

    all_issues, all_metrics = [], defaultdict(list)
    for fp in iter_files(args.path):
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except Exception as e:
            print(f"[警告] 读取失败，已跳过 {fp}: {e}", file=sys.stderr)
            continue
        issues, metrics, _ = check_text(text, fp)
        all_issues.extend(issues)
        for k, v in metrics.items():
            all_metrics[k].extend(v)

    if args.json:
        payload = {
            "issues": all_issues,
            "metrics": {k: v for k, v in all_metrics.items() if len({m['value'] for m in v}) > 1},
        }
        out = json.dumps(payload, ensure_ascii=False, indent=2)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(out)
            print(f"[完成] 已写入 {args.output}")
        else:
            print(out)
    else:
        md = render(all_issues, all_metrics, args.top)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(md)
            print(f"[完成] 已写入 {args.output}")
        else:
            print(md)

    n = sum(1 for i in all_issues if i["level"] in ("严重", "一般"))
    print(f"[汇总] 共 {len(all_issues)} 处线索（其中严重/一般 {n} 处）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
