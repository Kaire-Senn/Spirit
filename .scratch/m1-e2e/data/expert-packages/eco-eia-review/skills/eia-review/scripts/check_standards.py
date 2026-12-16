#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
环评报告法规与标准引用核查工具

扫描报告正文，抽取其中引用的法律法规与标准编号，与现行有效清单比对，
输出疑似废止/过期/格式不规范的引用，作为"校核维度四"的证据。

用法:
    python check_standards.py <文件或目录> [-o 输出文件] [--json]

示例:
    python check_standards.py ./eia_extract/chapters
    python check_standards.py 报告.txt -o 标准核查结果.md
    python check_standards.py 报告.txt --json

退出码: 0=无问题, 1=发现问题, 2=执行出错
注意: 本脚本只做机械比对，命中结果需人工复核（存在同一编号多版本、引用历史标准属正当情形）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- 废止/被替代清单
# 格式: 归一化编号 -> (状态, 说明)
# 归一化规则: 去空格、大写、破折号统一为 -
DEPRECATED = {
    # 法律与法规（2026-08-15 生态环境法典施行后废止）
    "环境影响评价法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "中华人民共和国环境影响评价法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "环境保护法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "中华人民共和国环境保护法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "大气污染防治法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "水污染防治法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "固体废物污染环境防治法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "环境噪声污染防治法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "噪声污染防治法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "土壤污染防治法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "海洋环境保护法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "放射性污染防治法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),
    "清洁生产促进法": ("严重", "已废止，2026-08-15 起由《生态环境法典》替代"),

    # 环境质量与排放标准
    "GB3095-2012": ("严重", "已废止，现行 GB 3095—2026（2026-03-01 实施）"),
    "GB3095-1996": ("严重", "已废止，现行 GB 3095—2026"),
    "GB12523-2011": ("严重", "已废止，现行 GB 12523—2025（2026-01-01 实施）"),
    "GB12523-90": ("严重", "已废止，现行 GB 12523—2025"),
    "GB18597-2001": ("严重", "已废止，现行 GB 18597-2023"),
    "GB18599-2001": ("严重", "已废止，现行 GB 18599-2020"),
    "GB/T14848-1993": ("严重", "已废止，现行 GB/T 14848-2017"),
    "GB13457-92": ("严重", "已废止，现行 GB 13457—2025（新建 2026-01-01、现有 2028-01-01）"),
    "GB19821-2005": ("严重", "已废止，现行 GB 19821—2025"),
    "GB27631-2011": ("严重", "已废止，现行 GB 19821—2025"),
    "GB25466-2010": ("一般", "大气部分已废止，现行 GB 25466.1—2025（新建 2026-01-01、现有 2027-07-01）"),
    "DB33/887-2013": ("严重", "已废止，现行 DB33/ 887—2025（2026-04-01 实施）"),
    "DB33/2046-2017": ("提示", "编号格式应为 DB33/ 2046—2017，请核对年份与当前有效性"),
    "GB20950-2007": ("严重", "已废止，现行 GB 20950—2020"),
    "GB20952-2007": ("严重", "已废止，现行 GB 20952—2020"),
    "GB26453-2011": ("严重", "已废止，现行 GB 26453—2022"),
    "GB29495-2013": ("严重", "已废止，现行 GB 26453—2022"),
    "GB21522-2008": ("严重", "已废止，现行 GB 21522—2024"),
    "GB18485-2001": ("严重", "已废止，现行 GB 18485-2014"),
    "GB16889-1997": ("严重", "已废止，现行 GB 16889-2008"),
    "GB8978-88": ("严重", "已废止，现行 GB 8978-1996"),
    "GB16297-1996": ("提示", "现行有效，但有行业标准时应优先执行行业标准；耐火材料项目已被 GB 46790—2025 覆盖"),
    "GB9078-1996": ("提示", "现行有效，但耐火材料项目已被 GB 46790—2025 覆盖"),
    "GB13271-2014": ("提示", "国家现行，浙江省 65 t/h 及以下锅炉应执行 DB33/ 1415—2025"),
    "GB13223-2011": ("提示", "国家现行，浙江省 65 t/h 以上燃油燃气锅炉应执行 DB33/ 1415—2025"),

    # 技术导则
    "HJ2.1-2011": ("严重", "已废止，现行 HJ 2.1-2016"),
    "HJ/T2.1-93": ("严重", "已废止，现行 HJ 2.1-2016"),
    "HJ/T2.2-1993": ("严重", "已废止，现行 HJ 2.2-2018"),
    "HJ2.2-2008": ("严重", "已废止，现行 HJ 2.2-2018"),
    "HJ/T2.3-1993": ("严重", "已废止，现行 HJ 2.3-2018"),
    "HJ2.3-93": ("严重", "已废止，现行 HJ 2.3-2018"),
    "HJ/T2.4-1995": ("严重", "已废止，现行 HJ 2.4-2021"),
    "HJ2.4-2009": ("严重", "已废止，现行 HJ 2.4-2021"),
    "HJ19-2011": ("严重", "已废止，现行 HJ 19-2022"),
    "HJ/T19-1997": ("严重", "已废止，现行 HJ 19-2022"),
    "HJ169-2004": ("严重", "已废止，现行 HJ 169-2018"),
    "HJ/T169-2004": ("严重", "已废止，现行 HJ 169-2018"),
    "HJ610-2011": ("严重", "已废止，现行 HJ 610-2016"),
    "HJ25.1-2014": ("严重", "已废止，现行 HJ 25.1—2019"),
    "HJ25.3-2014": ("严重", "已废止，现行 HJ 25.3—2019"),
    "HJ25.4-2014": ("严重", "已废止，现行 HJ 25.4—2019"),
    "HJ2.1-2016": ("提示", "现行有效；修订征求意见稿已新增温室气体、新污染物、排污许可衔接等要求"),
}

# ---------------------------------------------------------------- 匹配规则

DASHES = "–—－‐‑-"

STD_RE = re.compile(
    r"(?P<prefix>(?:GB/T|GB/Z|GB|HJ/T|HJ|DB\d{2}/T|DB\d{2}/|DB\d{2}|DB|GWKB|GHZB|JB|CB|SL|JT|NY|YY|CJ/T|CJ|JGJ|CECS|Q/))"
    r"\s*["
    + DASHES
    + r"]?\s*"
    r"(?P<num>\d{1,5}(?:[.·]\d{1,3})*)"
    r"\s*["
    + DASHES
    + r"]\s*"
    r"(?P<year>(?:19|20)\d{2})"
)

LAW_RE = re.compile(r"《\s*(中华人民共和国)?\s*(?P<name>[^》]{2,20}?法)\s*》")
LAW_YEAR_RE = re.compile(r"《\s*(?P<name>[^》]{2,26}?)\s*》\s*[（(]\s*(?P<year>(?:19|20)\d{2})\s*年?(?:修正|修订)?\s*[）)]")

NO_YEAR_RE = re.compile(
    r"(?P<prefix>(?:GB/T|GB|HJ/T|HJ|DB\d{2}/))\s*[" + DASHES + r"]?\s*"
    r"(?P<num>\d{1,5}(?:[.·]\d{1,3})*)\s*(?!\s*[" + DASHES + r"]\s*(?:19|20)\d{2})"
    r"(?=[^\d.·])"
)


def normalize(prefix: str, num: str, year: str) -> str:
    p = re.sub(r"\s+", "", prefix).upper()
    n = re.sub(r"[·]", ".", num).replace(" ", "")
    y = year.strip()
    return f"{p}{n}-{y}"


def scan_text(text: str, source: str):
    findings = []
    seen = set()

    def add(line_no, kind, raw, level, msg):
        key = (line_no, raw)
        if key in seen:
            return
        seen.add(key)
        findings.append({
            "source": source, "line": line_no, "kind": kind,
            "raw": raw.strip(), "level": level, "message": msg,
        })

    for i, line in enumerate(text.splitlines(), start=1):
        # 标准：带年份
        for m in STD_RE.finditer(line):
            norm = normalize(m.group("prefix"), m.group("num"), m.group("year"))
            if norm in DEPRECATED:
                level, msg = DEPRECATED[norm]
                add(i, "标准", m.group(0), level, f"{norm}：{msg}")
            else:
                alt = norm.replace("/", "")
                if alt in DEPRECATED:
                    level, msg = DEPRECATED[alt]
                    add(i, "标准", m.group(0), level, f"{alt}：{msg}")

        # 法规：优先按"《名称》（年份修正）"匹配，已命中的片段不再重复匹配
        taken = []
        for m in LAW_YEAR_RE.finditer(line):
            name = m.group("name").strip()
            hit = False
            for key, (level, msg) in DEPRECATED.items():
                if "法" in key and (key == name or key.endswith(name)):
                    add(i, "法规", m.group(0), level, f"《{name}》：{msg}")
                    hit = True
                    break
            if hit:
                taken.append(m.span())

        for m in LAW_RE.finditer(line):
            if any(s <= m.start() and m.end() <= e for s, e in taken):
                continue
            name = m.group("name").strip()
            for key, (level, msg) in DEPRECATED.items():
                if "法" in key and (key == name or key.endswith(name)):
                    add(i, "法规", m.group(0), level, f"《{name}》：{msg}")
                    break

        # 未标年份的标准
        for m in NO_YEAR_RE.finditer(line):
            ctx = line[max(0, m.start() - 40):m.end() + 40]
            if re.search(r"[" + DASHES + r"]\s*(?:19|20)\d{2}", ctx):
                continue
            add(i, "格式", m.group(0), "提示",
                f"{normalize(m.group('prefix'), m.group('num'), '')}未标注年份，"
                f"应补充实施年份（标准号+年份+名称）")

    return findings


def iter_files(path: str):
    """扫描目录下的文本文件；若存在 chapters/ 子目录则只扫描它，避免与全文重复计数。"""
    if os.path.isfile(path):
        yield path
        return
    if os.path.isdir(path):
        chap = os.path.join(path, "chapters")
        if os.path.isdir(chap) and any(
            f.lower().endswith((".txt", ".md", ".json")) for f in os.listdir(chap)
        ):
            path = chap
    for root, _, files in os.walk(path):
        for name in sorted(files):
            if name.lower().endswith((".txt", ".md", ".json")):
                yield os.path.join(root, name)


def render_markdown(findings) -> str:
    order = {"严重": 0, "一般": 1, "提示": 2}
    findings = sorted(findings, key=lambda f: (order.get(f["level"], 9), f["source"], f["line"]))
    lines = ["# 法规与标准引用核查结果", ""]
    if not findings:
        lines.append("未发现疑似废止或不规范的引用。")
        return "\n".join(lines)

    counts = {lv: sum(1 for f in findings if f["level"] == lv) for lv in ("严重", "一般", "提示")}
    lines.append(f"共发现 **{len(findings)}** 处：严重 {counts['严重']} 项、一般 {counts['一般']} 项、提示 {counts['提示']} 项。")
    lines.append("")
    lines.append("| 严重程度 | 类型 | 引用原文 | 位置 | 说明 |")
    lines.append("|---|---|---|---|---|")
    for f in findings:
        loc = f"{os.path.basename(f['source'])}:{f['line']}"
        raw = f["raw"].replace("|", "\\|")
        lines.append(f"| {f['level']} | {f['kind']} | `{raw}` | {loc} | {f['message']} |")
    lines.append("")
    lines.append("> 本结果由脚本机械比对生成，需人工复核。引用历史标准用于说明项目立项时点等正当情形的，可不计入问题。")
    return "\n".join(lines)


def _load_text(fp: str) -> str:
    """读取待核查文本。

    支持 .txt/.md 直接读取；.docx/.pdf/.doc 先调用 extract_report 提取纯文本。
    修复：此前对 .docx 按文本直读会静默返回空结果，造成"未发现问题"的假阴性。
    """
    ext = os.path.splitext(fp)[1].lower()
    if ext in (".docx", ".pdf", ".doc"):
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import extract_report
        if ext == ".pdf":
            text, _ = extract_report.extract_pdf(fp)
        else:
            path = extract_report._convert_doc_to_docx(fp) if ext == ".doc" else fp
            text, _ = extract_report.extract_docx(path)
        return text
    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()



def main() -> int:
    ap = argparse.ArgumentParser(description="核查环评报告中的法规与标准引用")
    ap.add_argument("path", help="文件（.txt/.md/.docx/.pdf/.doc）或目录")
    ap.add_argument("-o", "--output", help="输出 Markdown 文件路径")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出")
    args = ap.parse_args()

    if not os.path.exists(args.path):
        print(f"[错误] 路径不存在: {args.path}", file=sys.stderr)
        return 2

    findings = []
    for fp in iter_files(args.path):
        try:
            text = _load_text(fp)
        except Exception as e:
            print(f"[警告] 读取失败，已跳过 {fp}: {e}", file=sys.stderr)
            continue
        findings.extend(scan_text(text, fp))

    if args.json:
        out = json.dumps(findings, ensure_ascii=False, indent=2)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(out)
            print(f"[完成] 已写入 {args.output}")
        else:
            print(out)
    else:
        md = render_markdown(findings)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(md)
            print(f"[完成] 已写入 {args.output}")
        else:
            print(md)

    n = sum(1 for f in findings if f["level"] in ("严重", "一般"))
    print(f"[汇总] 共 {len(findings)} 处（其中严重/一般 {n} 处）")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
