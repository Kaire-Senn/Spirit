#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
环评报告文本提取工具
支持 .docx / .pdf / .doc，输出带章节与页码标记的纯文本，供环评校核/审核使用。

.doc 走**内置二进制直读**（解析 OLE + piece table），不调用 Word、不需要 LibreOffice；
仅当直读失败（文档加密或结构特殊）时才回退到 Word COM / LibreOffice 转换。

用法:
    python extract_text.py 报告.docx -o out.txt
    python extract_text.py 报告.pdf -o out.txt --page-marks
    python extract_text.py 报告.doc  -o out.txt
    python extract_text.py 报告.pdf --stdout | head -100

依赖:
    .docx -> python-docx   (pip install python-docx)
    .pdf  -> PyMuPDF       (pip install pymupdf)
    .doc  -> Microsoft Word COM（仅 Windows）或 LibreOffice
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile

# 允许从任意目录调用时 import 同目录的 doc_raw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


# ---------------------------------------------------------------- docx
def extract_docx(path):
    try:
        import docx
    except ImportError:
        raise RuntimeError("缺少 python-docx，请先安装：pip install python-docx")

    document = docx.Document(path)
    blocks = []
    body = document.element.body
    # 按文档流顺序遍历段落与表格
    for child in body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            from docx.text.paragraph import Paragraph
            text = Paragraph(child, document).text.strip()
            if text:
                blocks.append(_mark_heading(Paragraph(child, document), text))
        elif tag == "tbl":
            from docx.table import Table
            table = Table(child, document)
            blocks.append(render_table(table))
    return "\n\n".join(b for b in blocks if b)


def _mark_heading(paragraph, text):
    style = (paragraph.style.name or "").lower()
    if "heading" in style or "标题" in style:
        level = 1
        m = re.search(r"(\d+)", style)
        if m:
            level = int(m.group(1))
        return "\n" + "#" * min(level, 6) + " " + text
    return text


def render_table(table):
    rows = []
    for row in table.rows:
        cells = [c.text.strip().replace("\n", " ") for c in row.cells]
        if any(cells):
            rows.append(" | ".join(cells))
    if not rows:
        return ""
    return "[表格]\n" + "\n".join(rows) + "\n[/表格]"


# ---------------------------------------------------------------- pdf
def extract_pdf(path, page_marks=True):
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # 兼容旧版
        except ImportError:
            raise RuntimeError("缺少 PyMuPDF，请先安装：pip install pymupdf")

    doc = pymupdf.open(path)
    parts = []
    for i, page in enumerate(doc, 1):
        text = page.get_text("text")
        if not text.strip():
            continue
        if page_marks:
            parts.append(f"\n<<<第{i}页>>>\n" + text.strip())
        else:
            parts.append(text.strip())
    total = len(doc)
    doc.close()
    header = f"[PDF信息] 共 {total} 页\n"
    return header + "\n".join(parts)


# ---------------------------------------------------------------- doc
def extract_doc(path):
    """
    老式 .doc：优先内置二进制直读（零依赖、不启动 Word），
    失败再回退 Word COM / LibreOffice 转换。
    """
    try:
        from doc_raw import extract_doc as _raw
        text = _raw(path)
        if text and text.strip():
            print("[提示] .doc 已用内置解析器直读（未调用 Word/LibreOffice）", file=sys.stderr)
            return text
        raise RuntimeError("内置解析返回空文本")
    except Exception as exc:
        print(f"[提示] 内置解析失败（{type(exc).__name__}: {exc}），"
              f"尝试 Word/LibreOffice 转换……", file=sys.stderr)

    tmp_dir = tempfile.mkdtemp(prefix="eia_doc_")
    target = os.path.join(tmp_dir, "converted.docx")

    if sys.platform == "win32":
        try:
            import win32com.client  # noqa
            import pythoncom
            pythoncom.CoInitialize()
            word = win32com.client.Dispatch("Word.Application")
            word.Visible = False
            try:
                doc = word.Documents.Open(os.path.abspath(path), ReadOnly=True)
                doc.SaveAs2(os.path.abspath(target), FileFormat=16)  # docx
                doc.Close(False)
            finally:
                word.Quit()
            return extract_docx(target)
        except ImportError:
            pass
        except Exception as exc:
            print(f"[提示] Word COM 转换失败（{exc}），尝试 LibreOffice……", file=sys.stderr)

    for soffice in ("soffice", "libreoffice",
                    r"C:\Program Files\LibreOffice\program\soffice.exe"):
        try:
            subprocess.run([soffice, "--headless", "--convert-to", "docx",
                            "--outdir", tmp_dir, os.path.abspath(path)],
                           check=True, capture_output=True, timeout=120)
            produced = os.path.join(tmp_dir,
                                    os.path.splitext(os.path.basename(path))[0] + ".docx")
            if os.path.exists(produced):
                return extract_docx(produced)
        except Exception:
            continue

    raise RuntimeError(
        "无法解析 .doc 文件。请二选一：\n"
        "  1) 用 Word 手动另存为 .docx 后重试；\n"
        "  2) 安装依赖：pip install pywin32（Windows + 已装 Word）或安装 LibreOffice。"
    )


# ---------------------------------------------------------------- main
def main():
    parser = argparse.ArgumentParser(description="环评报告文本提取（doc/docx/pdf）")
    parser.add_argument("file", help="报告文件路径")
    parser.add_argument("-o", "--output", help="输出 txt 路径；省略则输出到 stdout")
    parser.add_argument("--page-marks", action="store_true", default=True,
                        help="PDF 保留页码标记（默认开启）")
    parser.add_argument("--no-page-marks", dest="page_marks", action="store_false",
                        help="PDF 关闭页码标记")
    parser.add_argument("--stdout", action="store_true", help="强制只输出到终端")
    args = parser.parse_args()

    src = args.file
    if not os.path.isfile(src):
        print(f"[错误] 文件不存在：{src}", file=sys.stderr)
        return 2

    ext = os.path.splitext(src)[1].lower()
    if ext == ".docx":
        text = extract_docx(src)
    elif ext == ".pdf":
        text = extract_pdf(src, page_marks=args.page_marks)
    elif ext == ".doc":
        text = extract_doc(src)
    elif ext in (".txt", ".md"):
        with open(src, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    else:
        print(f"[错误] 不支持的格式：{ext}（仅支持 .doc/.docx/.pdf/.txt/.md）", file=sys.stderr)
        return 2

    text = re.sub(r"\n{4,}", "\n\n\n", text).strip()
    stats = (f"\n\n[提取统计] 字符数 {len(text)}，行数 {text.count(chr(10)) + 1}\n")

    if args.output and not args.stdout:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text + stats)
        print(f"[完成] 已提取 {len(text)} 字符 -> {args.output}")
    else:
        print(text)
        print(stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
