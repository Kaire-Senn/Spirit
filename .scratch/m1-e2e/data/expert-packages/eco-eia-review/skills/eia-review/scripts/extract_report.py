#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
环评报告文本提取工具

支持 .docx（纯标准库解析，无需安装依赖）、.pdf（需 pymupdf）、.doc（**内置二进制直读，
不调用 Word/LibreOffice**，仅在直读失败时才回退到 Word COM / LibreOffice 转换）。
输出纯文本，可按章节切分，便于后续分块送入模型进行校核/审核。

用法:
    python extract_report.py <输入文件> [-o 输出目录] [--chapters] [--min-len N]

示例:
    python extract_report.py 报告.docx -o ./out --chapters
    python extract_report.py 报告.pdf -o ./out

输出:
    <输出目录>/<文件名>.txt              全文
    <输出目录>/chapters/xx_章节名.txt     (--chapters 时) 按一级/二级标题切分
    <输出目录>/<文件名>.meta.json         元信息（页数/段落数/章节索引/字数）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

# 允许从任意目录调用时 import 同目录的 doc_raw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# 章节标题：1 / 1.1 / 一、 / （一） / 第一章 / 1.1.1
HEADING_PATTERNS = [
    re.compile(r"^\s*第?\s*[0-9]{1,2}\s*[章节篇]\s*[、.\s]?\s*\S+"),
    re.compile(r"^\s*[（(][一二三四五六七八九十]+[）)]\s*\S+"),
    re.compile(r"^\s*[一二三四五六七八九十]+\s*[、.]\s*\S+"),
    re.compile(r"^\s*[0-9]{1,2}(\.[0-9]{1,2}){0,2}\s*[、.\s]\s*\S+"),
]

MAX_HEADING_LEN = 60


def is_heading(line: str) -> int:
    """返回标题层级(1/2/3)，非标题返回 0。"""
    line = line.strip()
    if not line or len(line) > MAX_HEADING_LEN:
        return 0
    if re.match(r"^\s*第\s*[一二三四五六七八九十百]+\s*[章节篇]", line):
        return 1
    if re.match(r"^\s*[0-9]{1,2}\s*[、.]\s*\S+", line):
        return 1
    if re.match(r"^\s*[0-9]{1,2}\.[0-9]{1,2}\s*[、.\s]\s*\S+", line):
        return 2
    if re.match(r"^\s*[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{1,2}\s*[、.\s]\s*\S+", line):
        return 3
    if re.match(r"^\s*[（(][一二三四五六七八九十]+[）)]", line):
        return 1
    if re.match(r"^\s*[一二三四五六七八九十]+\s*[、.]\s*\S+", line):
        return 1
    return 0


# ---------------------------------------------------------------- docx

def _para_text(p) -> str:
    parts = []
    for node in p.iter():
        if node.tag == W + "t":
            parts.append(node.text or "")
        elif node.tag == W + "tab":
            parts.append("\t")
        elif node.tag in (W + "br", W + "cr"):
            parts.append("\n")
    return "".join(parts)


def _looks_like_heading(p) -> int:
    style = p.find(f"./{W}pPr/{W}pStyle")
    if style is not None:
        val = (style.get(W + "val") or "").lower()
        m = re.search(r"heading\s*(\d)", val)
        if m:
            return min(int(m.group(1)), 9)
        if "heading" in val or "title" in val:
            return 1
        if val.isdigit():
            return int(val)
    return 0


def extract_docx(path: str) -> tuple[str, list[tuple[int, str]]]:
    """返回 (全文, [(行号, 标题文本, 层级)])"""
    lines: list[str] = []
    headings: list[tuple[int, str, int]] = []

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        target = "word/document.xml" if "word/document.xml" in names else None
        if not target:
            raise RuntimeError(f"不是有效的 docx 文件: {path}")
        root = ET.fromstring(z.read(target))

    body = root.find(W + "body")
    if body is None:
        raise RuntimeError(f"docx 结构异常: {path}")

    # 只遍历 body 直接子节点（p / tbl），避免表格内段落被重复遍历
    for el in list(body):
        if el.tag == W + "tbl":
            rows = _tbl_rows(el)
            if rows:
                lines.append("")
                lines.append("[表格]")
                lines.extend(rows)
                lines.append("[/表格]")
                lines.append("")
            continue
        if el.tag != W + "p":
            continue
        text = _para_text(el).strip()
        if not text:
            continue
        lines.append(text)
        lvl = _looks_like_heading(el)
        if lvl:
            headings.append((len(lines) - 1, text, lvl))

    return "\n".join(lines), headings


def _tbl_rows(tbl) -> list[str]:
    """把 docx 表格渲染成 '单元格 | 单元格' 形式的行，保留表格结构。"""
    rows: list[str] = []
    for tr in tbl.findall(W + "tr"):
        cells: list[str] = []
        for tc in tr.findall(W + "tc"):
            buf = [_para_text(p).strip() for p in tc.iter(W + "p")]
            txt = " ".join(" ".join(buf).split())
            cells.append(txt)
        if any(cells):
            rows.append(" | ".join(cells))
    return rows


# ---------------------------------------------------------------- pdf

def extract_pdf(path: str) -> tuple[str, list[tuple[int, str, int]]]:
    try:
        import fitz  # pymupdf
    except ImportError:
        raise RuntimeError(
            "提取 PDF 需要 pymupdf，请先安装: pip install pymupdf\n"
            "或先将 PDF 转换为 docx 再提取。"
        )

    doc = fitz.open(path)
    lines: list[str] = []
    headings: list[tuple[int, str, int]] = []

    for page_no, page in enumerate(doc, start=1):
        lines.append(f"\n<<<第 {page_no} 页>>>")
        raw = page.get_text("text") or ""
        for raw_line in raw.splitlines():
            text = raw_line.strip()
            if not text:
                continue
            lines.append(text)
            lvl = is_heading(text)
            if lvl:
                headings.append((len(lines) - 1, text, lvl))

    doc.close()
    return "\n".join(lines), headings


# ---------------------------------------------------------------- doc

def _convert_doc_to_docx(path: str) -> str:
    tmpdir = tempfile.mkdtemp(prefix="eia_doc_")
    if sys.platform == "win32":
        try:
            import win32com.client  # pywin32

            word = win32com.client.Dispatch("Word.Application")
            word.Visible = False
            try:
                doc = word.Documents.Open(os.path.abspath(path), ReadOnly=True)
                out = os.path.join(tmpdir, os.path.splitext(os.path.basename(path))[0] + ".docx")
                doc.SaveAs(out, FileFormat=16)  # 16 = docx
                doc.Close(False)
            finally:
                word.Quit()
            return out
        except Exception:
            pass

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        subprocess.run(
            [soffice, "--headless", "--convert-to", "docx", "--outdir", tmpdir, path],
            check=True, capture_output=True, timeout=300,
        )
        base = os.path.splitext(os.path.basename(path))[0] + ".docx"
        return os.path.join(tmpdir, base)

    raise RuntimeError(
        "提取 .doc 需要 Microsoft Word（pywin32）或 LibreOffice（soffice）。\n"
        "建议：手动将 .doc 另存为 .docx 后重试。"
    )


# ---------------------------------------------------------------- 章节切分

def split_chapters(lines: list[str], headings: list[tuple[int, str, int]], min_level: int):
    marks = [(idx, text) for idx, text, lvl in headings if lvl <= min_level]
    if not marks:
        return {}
    chapters = {}
    for i, (start, title) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(lines)
        safe = re.sub(r'[\\/:*?"<>|\s]+', "_", title)[:50].strip("_") or f"ch{i+1}"
        chapters[f"{i+1:02d}_{safe}"] = "\n".join(lines[start:end]).strip()
    return chapters


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description="提取环评报告文本（docx/pdf/doc）")
    ap.add_argument("input", help="输入文件路径")
    ap.add_argument("-o", "--output", default="./eia_extract", help="输出目录（默认 ./eia_extract）")
    ap.add_argument("--chapters", action="store_true", help="按章节切分输出")
    ap.add_argument("--level", type=int, default=1, choices=[1, 2, 3],
                    help="切分所依据的标题层级，1 为最粗（默认 1）")
    ap.add_argument("--min-len", type=int, default=0, help="仅输出字数不少于 N 的章节")
    args = ap.parse_args()

    src = os.path.abspath(args.input)
    if not os.path.isfile(src):
        print(f"[错误] 文件不存在: {src}", file=sys.stderr)
        return 1

    ext = os.path.splitext(src)[1].lower()
    converted = None
    try:
        if ext == ".docx":
            full, headings = extract_docx(src)
        elif ext == ".pdf":
            full, headings = extract_pdf(src)
        elif ext == ".doc":
            # 优先内置直读：解析 OLE + piece table，不启动 Word、不装依赖
            try:
                from doc_raw import extract_doc
                full = extract_doc(src)
                headings = [(i, ln.strip(), lvl) for i, ln in enumerate(full.splitlines())
                            if (lvl := is_heading(ln))]
                print("[提示] .doc 已用内置解析器直读（未调用 Word/LibreOffice）")
            except Exception as e:
                print(f"[提示] 内置解析失败（{type(e).__name__}: {e}），"
                      f"回退到 Word/LibreOffice 转换……", file=sys.stderr)
                converted = _convert_doc_to_docx(src)
                full, headings = extract_docx(converted)
        elif ext in (".txt", ".md"):
            with open(src, "r", encoding="utf-8", errors="ignore") as f:
                full = f.read()
            headings = [(i, ln.strip(), lvl) for i, ln in enumerate(full.splitlines())
                        if (lvl := is_heading(ln))]
        else:
            print(f"[错误] 不支持的格式: {ext}（支持 .docx/.pdf/.doc/.txt/.md）", file=sys.stderr)
            return 1
    except Exception as e:
        print(f"[错误] 提取失败: {e}", file=sys.stderr)
        return 1
    finally:
        if converted and os.path.isdir(os.path.dirname(converted)):
            shutil.rmtree(os.path.dirname(converted), ignore_errors=True)

    os.makedirs(args.output, exist_ok=True)
    stem = os.path.splitext(os.path.basename(src))[0]

    out_txt = os.path.join(args.output, f"{stem}.txt")
    with open(out_txt, "w", encoding="utf-8") as f:
        f.write(full)

    chapters: dict[str, str] = {}
    if args.chapters:
        chapters = split_chapters(full.splitlines(), headings, args.level)
        if chapters:
            cdir = os.path.join(args.output, "chapters")
            os.makedirs(cdir, exist_ok=True)
            kept = 0
            for name, body in chapters.items():
                if len(body) < args.min_len:
                    continue
                with open(os.path.join(cdir, f"{name}.txt"), "w", encoding="utf-8") as f:
                    f.write(body)
                kept += 1
            print(f"[完成] 章节切分: {kept}/{len(chapters)} 个章节 -> {cdir}")

    meta = {
        "source": src,
        "chars": len(full),
        "lines": len(full.splitlines()),
        "headings": [{"line": i, "title": t, "level": l} for i, t, l in headings],
        "chapters": [{"file": k, "chars": len(v)} for k, v in chapters.items()],
        "pages": len(re.findall(r"<<<第 \d+ 页>>>", full)) or None,
    }
    meta_path = os.path.join(args.output, f"{stem}.meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"[完成] 全文: {out_txt}")
    print(f"       字数 {meta['chars']}，行数 {meta['lines']}，识别标题 {len(headings)} 处")
    print(f"       元信息: {meta_path}")
    if not headings:
        print("[提示] 未识别到章节标题。报告可能未使用标题样式，建议改用 --level 参数或直接按字数分块阅读。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
