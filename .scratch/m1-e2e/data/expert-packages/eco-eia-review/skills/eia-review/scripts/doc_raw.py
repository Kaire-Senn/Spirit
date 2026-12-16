#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
doc_raw.py —— 零依赖 .doc 文本直读器

直接解析 .doc 的二进制结构（OLE 复合文档 → FIB → piece table），
**不调用 Microsoft Word、不调用 LibreOffice、不依赖 pywin32/olefile/antiword**。

为什么需要它：
    .docx 是 zip+XML，标准库就能读（见 extract_report.py）；
    .doc 是 Word 97-2003 的 OLE 复合二进制格式，传统做法只能"另存为 docx"再读，
    一旦机器上没装 Word/LibreOffice 就断链。本模块把这件事变成纯 Python 解析。

覆盖范围：
    Word 97-2003（nFib >= 0x00C1）走 piece table；Word 6/95（nFib <= 0x0065）走 fcMin 直读。
    提取文档正文流（含表格文本），不含页眉页脚、脚注、文本框、图片。
    段落与表格单元格用 \\r、\\x07 分隔，本模块将其还原为换行，保留段落结构。

用法:
    python doc_raw.py 报告.doc -o 报告.txt
    python doc_raw.py 报告.doc --stdout | head -50

作为库使用:
    from doc_raw import extract_doc
    text = extract_doc("报告.doc")
"""

from __future__ import annotations

import argparse
import os
import re
import struct
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


class DocError(Exception):
    pass


def _u16(b: bytes, off: int) -> int:
    return struct.unpack_from("<H", b, off)[0]


def _u32(b: bytes, off: int) -> int:
    return struct.unpack_from("<I", b, off)[0]


# ==================================================================== OLE

_SECTOR = 512
_MINI_SECTOR = 64
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_FREE = 0xFFFFFFFF
_EOC = 0xFFFFFFFE


class _DirEntry:
    __slots__ = ("name", "type", "left", "right", "child", "start", "size")

    def __init__(self, b: bytes):
        name_len = _u16(b, 64)
        try:
            self.name = b[: max(0, name_len - 2)].decode("utf-16-le", "ignore")
        except Exception:
            self.name = ""
        self.type = b[66]          # 1=storage 2=stream 5=root
        self.left = _u32(b, 68)
        self.right = _u32(b, 72)
        self.child = _u32(b, 76)
        self.start = _u32(b, 116)
        self.size = _u32(b, 120)


class CfbReader:
    """OLE 复合文档（CFB）最小实现：够读 WordDocument / 0Table / 1Table 流即可。"""

    def __init__(self, buf: bytes):
        if buf[:8] != _OLE_MAGIC:
            raise DocError("不是 OLE 复合文档，可能不是 .doc（RTF 伪装成 .doc 很常见）")
        self.buf = buf
        self.mini_cutoff = _u32(buf, 56) or 4096
        self.dir_start = _u32(buf, 48)
        self.minifat_start = _u32(buf, 60)
        self.minifat_count = _u32(buf, 64)
        self.difat_start = _u32(buf, 68)
        self.difat_count = _u32(buf, 72)

        self.fat = self._build_fat()
        self.minifat = self._build_minifat()
        self.entries = self._read_dir()
        self.root = next((e for e in self.entries if e.type == 5), None)
        if self.root is None:
            raise DocError("OLE 目录缺少根条目")

    # ---- FAT / MiniFAT ----

    def _sec(self, n: int) -> int:
        return _SECTOR + n * _SECTOR

    def _build_fat(self) -> list[int]:
        """
        注意层级关系，别搞反：
            DIFAT 存的是「FAT 扇区的扇区号」，FAT 扇区的内容才是「下一个数据扇区号」。
        即 header.DIFAT -> FAT 扇区列表 -> FAT 表 -> 数据扇区链。
        """
        fat_sectors: list[int] = []
        # header 内置 109 个 DIFAT 项
        for i in range(109):
            s = _u32(self.buf, 76 + i * 4)
            if s == _EOC:
                break
            if s == _FREE:
                continue
            fat_sectors.append(s)
        # 其余 FAT 扇区号存放在 DIFAT 扇区链中
        nxt, seen = self.difat_start, set()
        while nxt not in (_FREE, _EOC) and nxt not in seen:
            seen.add(nxt)
            base = self._sec(nxt)
            if base + _SECTOR > len(self.buf):
                break
            for i in range(127):
                s = _u32(self.buf, base + i * 4)
                if s == _EOC:
                    break
                if s == _FREE:
                    continue
                fat_sectors.append(s)
            nxt = _u32(self.buf, base + 127 * 4)

        fat: list[int] = []
        for s in fat_sectors:
            base = self._sec(s)
            if base + _SECTOR > len(self.buf):
                break
            for i in range(128):
                fat.append(_u32(self.buf, base + i * 4))
        return fat

    def _build_minifat(self) -> list[int]:
        minifat: list[int] = []
        nxt, seen = self.minifat_start, set()
        while nxt not in (_FREE, _EOC) and nxt not in seen and len(seen) < self.minifat_count + 8:
            seen.add(nxt)
            base = self._sec(nxt)
            if base + _SECTOR > len(self.buf):
                break
            for i in range(128):
                minifat.append(_u32(self.buf, base + i * 4))
            nxt = self.fat[nxt] if nxt < len(self.fat) else _EOC
        return minifat

    # ---- 目录 ----

    def _read_dir(self) -> list[_DirEntry]:
        entries: list[_DirEntry] = []
        for base in self._chain(self.fat, self._sec, self.dir_start):
            for i in range(4):
                off = base + i * 128
                if off + 128 <= len(self.buf):
                    entries.append(_DirEntry(self.buf[off:off + 128]))
        return entries

    def find(self, name: str):
        """按名字找流（线性扫描，Word 文档目录条目很少且名字唯一）"""
        for e in self.entries:
            if e.type == 2 and e.name == name:
                return e
        return None

    # ---- 扇区链 ----

    def _chain(self, fat, off_fn, start):
        """生成器：沿 FAT 链产出各扇区的数据起始偏移"""
        n = start
        seen = set()
        while n not in (_FREE, _EOC) and n not in seen:
            seen.add(n)
            base = off_fn(n)
            if base < 0 or base + _SECTOR > len(self.buf):
                return
            yield base
            n = fat[n] if n < len(fat) else _EOC

    def _read_chain(self, fat, off_fn, start, size, ssize, src=None):
        src = self.buf if src is None else src
        out = bytearray()
        n = start
        seen = set()
        while len(out) < size and n not in (_FREE, _EOC) and n not in seen:
            seen.add(n)
            base = off_fn(n)
            if base < 0 or base + ssize > len(src):
                break
            out += src[base:base + ssize]
            n = fat[n] if n < len(fat) else _EOC
        return bytes(out[:size])

    def read_stream(self, e: _DirEntry, force_size=None) -> bytes:
        size = force_size if force_size is not None else e.size
        if size <= 0:
            return b""
        if size >= self.mini_cutoff:
            return self._read_chain(self.fat, self._sec, e.start, size, _SECTOR)
        # 小流走 mini stream（根条目的 start 指向 mini stream，size 为 mini stream 字节数）
        mini = self._read_chain(self.fat, self._sec, self.root.start, self.root.size, _SECTOR)
        return self._read_chain(
            self.minifat, lambda n: n * _MINI_SECTOR, e.start, size, _MINI_SECTOR, src=mini
        )


# ==================================================================== Word 二进制

# piece table 里 fc 的标志位（沿用 antiword/catdoc 的实战判据）
_FC_COMPRESSED_FLAG = 0x40000000
_FC_VALUE_MASK = 0x3FFFFFFF

# 还原为换行：\r 段落结束，\x07 表格单元格/行结束，\x0b \x0c 软/硬分页
_BREAKS = re.compile(r"[\r\x07\x0b\x0c]")
# 正文里不该出现的控制字符（\x01 图片、\x08 修订标记、\x13-\x15 域代码等）。
# 注意不含 \x0a(\n)：RTF 分支会用它表示分段，绝不能删。
_JUNK = re.compile(r"[\x00-\x06\x08-\x09\x0b-\x0c\x0e-\x1f\x7f]")


def _clean(text: str) -> str:
    text = _JUNK.sub("", text)
    text = _BREAKS.sub("\n", text)
    # 连续空行压缩
    return re.sub(r"\n{3,}", "\n\n", text)


def _cjk_score(s: str) -> float:
    """
    解码质量评分：环评报告主体是中文，正确解码的 CJK/常用标点/数字占比必然高。
    比"坏字符比例"可靠得多——错位解码出来的往往仍是合法 Unicode 码位
    （如 U+0B7A 这类），坏字符判据抓不到。
    """
    if not s:
        return 0.0
    good = 0
    for ch in s:
        o = ord(ch)
        if 0x4E00 <= o <= 0x9FFF:          # CJK 统一汉字
            good += 1
        elif ch in "，。、；：（）《》％℃—·":
            good += 1
        elif ch in " \t\n":
            good += 1
        elif ch.isalnum() and o < 0x2500:  # 排除制表符等图形字符
            good += 1
    return good / len(s)


def _decode_piece(wd: bytes, fc: int, nchars: int, utf16: bool) -> str:
    if utf16:
        raw = wd[fc:fc + nchars * 2]
        return raw.decode("utf-16-le", "ignore")
    raw = wd[fc:fc + nchars]
    return raw.decode("cp1252", "ignore")


def _pieces_from_clx(table: bytes, fc_clx: int, lcb_clx: int):
    """解析 Clx → PlcPcd → 生成 (cp_start, cp_end, fc, utf16)"""
    pos = fc_clx
    end = min(fc_clx + lcb_clx, len(table))
    while pos < end:
        tag = table[pos]
        if tag == 1:  # Prc：段落属性，跳过
            if pos + 3 > end:
                return
            cb = struct.unpack_from("<h", table, pos + 1)[0]
            pos += 3 + max(cb, 0)
            continue
        if tag != 2:  # Pcdt 才是我们要的
            return
        if pos + 5 > end:
            return
        lcb = _u32(table, pos + 1)
        plc_start = pos + 5
        plc = table[plc_start:plc_start + lcb]
        if lcb < 16:
            return
        n = (len(plc) - 4) // 12
        for i in range(n):
            cp_start = _u32(plc, i * 4)
            cp_end = _u32(plc, (i + 1) * 4)
            pcd = 4 * (n + 1) + i * 8
            if pcd + 6 > len(plc):
                break
            fc_raw = _u32(plc, pcd + 2)
            # 位判据（antiword/catdoc 实战结论）：置位 = 该 piece 是 8 位压缩文本，
            # 未置位 = UTF-16。注意别搞反——反了会让 fc 多除一次 2，全部落到 FIB 区变成乱码。
            compressed = bool(fc_raw & _FC_COMPRESSED_FLAG)
            fc = fc_raw & _FC_VALUE_MASK
            if compressed:
                fc //= 2
            yield cp_start, cp_end, fc, (not compressed)
        return


def _fib_fcclx(wd: bytes) -> tuple[int, int]:
    """
    定位 fcClx / lcbClx。

    坑：MS-DOC 里 fcClx 的「索引 66」指的是 fibRgFcLcb 中 **4 字节字段**的序号，
    不是 8 字节「fc+lcb 对」的序号。所以字节偏移是 base + 66*4，不是 base + 66*8。
    （Word 97 实测：base=154 -> 偏移 418 = 0x1A2）
    """
    try:
        csw = _u16(wd, 32)
        off = 34 + csw * 2
        cslw = _u16(wd, off)
        off += 2 + cslw * 4
        off += 2  # 跳过 cbRgFcLcb
        fc = _u32(wd, off + 66 * 4)
        lcb = _u32(wd, off + 66 * 4 + 4)
        if 0 < lcb < len(wd) and fc < len(wd):
            return fc, lcb
    except Exception:
        pass
    # 回退：Word 97 固定布局（csw=14, cslw=22）下 fcClx 在 0x01A2
    return _u32(wd, 0x01A2), _u32(wd, 0x01A6)


def extract_doc_bytes(buf: bytes) -> str:
    ole = CfbReader(buf)

    wd_entry = ole.find("WordDocument")
    if wd_entry is None:
        raise DocError("未找到 WordDocument 流，文件可能损坏或不是 Word 文档")
    wd = ole.read_stream(wd_entry)

    n_fib = _u16(wd, 2)

    # Word 6/95：无 piece table，正文从 fcMin 起连续存放（8 位）
    if n_fib <= 0x0065:
        fc_min = _u32(wd, 0x18)
        fc_mac = _u32(wd, 0x1C)
        if fc_mac <= fc_min:
            fc_mac = len(wd)
        return _clean(wd[fc_min:fc_mac].decode("cp1252", "ignore"))

    # 表流：由 FIB flags 的 bit 9 决定 0Table 还是 1Table
    flags = _u16(wd, 10)
    which = (flags >> 9) & 1
    names = ["1Table", "0Table"] if which else ["0Table", "1Table"]
    table = None
    for nm in names:
        e = ole.find(nm)
        if e is not None:
            table = ole.read_stream(e)
            break
    if table is None:
        raise DocError("未找到 0Table/1Table 流，无法定位 piece table")

    fc_clx, lcb_clx = _fib_fcclx(wd)
    out: list[str] = []
    for cp_start, cp_end, fc, utf16 in _pieces_from_clx(table, fc_clx, lcb_clx):
        nchars = cp_end - cp_start
        if nchars <= 0 or fc >= len(wd):
            continue
        text = _decode_piece(wd, fc, nchars, utf16)
        # 双重保险：若位判据失灵，用 CJK 占比在两种解释里择优
        alt = _decode_piece(wd, fc, nchars, not utf16)
        if _cjk_score(alt) > _cjk_score(text) + 0.15:
            text = alt
        out.append(text)

    if not out:
        raise DocError("piece table 未解析出任何文本，文档可能加密或使用了不支持的存储方式")
    return _clean("".join(out))


# ==================================================================== RTF 兜底

# RTF 里不产生正文的控制组，整组丢弃
_RTF_DROP_GROUPS = (
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "objdata",
    "listtable", "listoverridetable", "revtbl", "rsidtbl", "generator",
    "latentstyles", "datastore", "xmlnstbl", "fldinst", "creatim", "revtim",
    "printim", "bkmkstart", "bkmkend", "filetbl", "pntext",
)
# RTF 代码页 -> Python 编码
_RTF_CODEPAGES = {936: "gbk", 950: "big5", 932: "shift_jis", 949: "cp949",
                  65001: "utf-8", 1252: "cp1252", 437: "cp437", 850: "cp850"}


def _rtf_decode(buf: bytes) -> str:
    """按 \\ansicpg 声明选编码；中文 RTF 常声明 936，猜错就用 CJK 评分择优。"""
    enc = None
    m = re.search(rb"\\ansicpg(\d+)", buf[:8192])
    if m:
        enc = _RTF_CODEPAGES.get(int(m.group(1)))
    candidates = [enc] if enc else []
    candidates += ["cp1252", "gbk", "utf-8", "big5"]
    best, best_score = "", -1.0
    for c in candidates:
        try:
            s = buf.decode(c, "ignore")
        except LookupError:
            continue
        sc = _cjk_score(s)
        if sc > best_score:
            best, best_score = s, sc
        if sc > 0.8:  # 够好了，别再试
            break
    return best


def _extract_rtf(buf: bytes) -> str:
    """
    有些报告导出的 .doc 其实是 RTF，做最小剥离。

    核心：用「花括号平衡栈」逐组解析，而不是正则——因为控制组可无限嵌套
    （如 {\fonttbl{\f0\fnil\fangsong;}{\f1\fnil\fangsong;}}），
    正则 `[^{}]*` 匹配不到内层，会把正文连带剥坏。
    """
    text = _rtf_decode(buf).strip()

    # 1) 剥掉最外层文档组
    if text.startswith("{") and text.endswith("}"):
        text = text[1:-1]

    # 2) 花括号平衡解析，丢弃声明控制组、保留正文与 \par/\line
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c != "{":
            out.append(c)
            i += 1
            continue
        # 找到与本 { 平衡的 }
        depth, j = 1, i + 1
        while j < n and depth:
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
            j += 1
        seg = text[i + 1:j - 1]
        m = re.match(r"\s*\\\*?\\?([a-zA-Z]+)", seg)
        kw = m.group(1).lower() if m else ""
        # 丢弃：非正文控制组，或纯格式/字体声明（无中文字符）
        drop = kw in _RTF_DROP_GROUPS or (kw and _cjk_score(seg) < 0.01)
        if not drop:
            # 保留正文：去掉包裹花括号，但保留内部可能有的 \par
            out.append(seg)
        i = j
    text = "".join(out)

    # 3) 分段控制字 -> 换行（必须在删其余控制字之前）。
    # 坑：`\pard`（段落属性重置）也以 `\par` 开头，直接 replace 会把它拆成 `\nd` 残留字母 d。
    # 用正则要求 \par/\line 后是空格、反斜杠或行尾（\pard 后跟其他字母则不算）。
    text = re.sub(r"\\par(?=\s|\\|$)", "\n", text)
    text = re.sub(r"\\line(?=\s|\\|$)", "\n", text)
    text = text.replace("\\tab", "\t")

    # 4) 十六进制转义与其余控制字
    text = re.sub(r"\\'[0-9a-fA-F]{2}", "", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d*", "", text)
    text = text.replace("{\\*", "").replace("{", "").replace("}", "")

    # 5) 行内空白压缩，去掉首尾空行
    text = "\n".join(ln.strip() for ln in text.splitlines())
    return _clean(text)


# ==================================================================== 入口

def extract_doc(path: str) -> str:
    with open(path, "rb") as f:
        head = f.read(8)
        f.seek(0)
        buf = f.read()

    if head[:8] == _OLE_MAGIC:
        return extract_doc_bytes(buf)
    if head[:5] == b"{\\rtf":
        text = _extract_rtf(buf)
        # 剥不干净就别硬凑，抛错让上层回退到 Word/LibreOffice
        if _cjk_score(text) < 0.3 and len(text.strip()) < 20:
            raise DocError("RTF 内容解析结果异常，建议改用 Word/LibreOffice 转换")
        return text
    if head[:2] == b"PK":
        raise DocError("该文件实为 .docx（zip 包），请改用 docx 解析器")
    if head[:4] == b"%PDF":
        raise DocError("该文件实为 .pdf，请改用 PDF 解析器")
    raise DocError("无法识别的文件格式（既不是 OLE .doc，也不是 RTF）")


def main() -> int:
    ap = argparse.ArgumentParser(description="零依赖 .doc 文本直读器（不调用 Word/LibreOffice）")
    ap.add_argument("input", help=".doc 文件路径")
    ap.add_argument("-o", "--output", help="输出 txt 路径；省略则输出到终端")
    args = ap.parse_args()

    if not os.path.isfile(args.input):
        print(f"[错误] 文件不存在: {args.input}", file=sys.stderr)
        return 1
    try:
        text = extract_doc(args.input)
    except DocError as e:
        print(f"[错误] {e}", file=sys.stderr)
        return 2

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"[完成] 已提取 {len(text)} 字符 -> {args.output}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
