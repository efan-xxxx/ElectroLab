import csv
from dataclasses import dataclass, field
import hashlib
import io
import math
import re
from pathlib import Path

import pandas as pd

from .model import DataError, Source


@dataclass(frozen=True)
class RawTable:
    source: Source
    frame: pd.DataFrame
    lines: tuple[int, ...]
    warnings: tuple[str, ...] = ()
    metadata: dict = field(default_factory=dict)


def _smartlab(path, payload, content, encoding):
    lines = content.splitlines()
    def pair(line):
        parts = line.split()
        return len(parts) == 2 and all(_is_number(p) and math.isfinite(float(p)) for p in parts)
    start = next((i for i in range(len(lines)-1) if pair(lines[i]) and pair(lines[i+1])), None)
    if start is None:
        raise DataError("RAS_RAW 未找到连续的角度–强度数值行。")
    # Numeric-looking records before the confirmed start signal a damaged first point.
    for i, line in enumerate(lines[:start]):
        if line.strip() and not line.lstrip().startswith(("*", "#")):
            raise DataError(f"RAS_RAW 第 {i+1} 行有无法识别的数据或缺失值。")
    rows, numbers, blanks = [], [], []
    for i in range(start, len(lines)):
        if not lines[i].strip():
            blanks.append(i+1)
            continue
        if not pair(lines[i]):
            raise DataError(f"RAS_RAW 第 {i+1} 行应为两列有限数值，发现异常字符或缺失值。")
        rows.append(lines[i].split())
        numbers.append(i+1)
    counts = re.findall(r'^\s*\*MEAS_DATA_COUNT\s+"?(\d+)"?\s*$', content, re.MULTILINE)
    if counts and (len(set(counts)) != 1 or int(counts[0]) != len(rows)):
        raise DataError(f"RAS_RAW 声明 {', '.join(counts)} 个数据点，实际读取 {len(rows)} 个。")
    source = Source(path, hashlib.sha256(payload).hexdigest(), encoding, "whitespace", False, "rigaku-smartlab")
    warnings = (f"数据区空行（原文件行号）：{', '.join(map(str, blanks))}",) if blanks else ()
    return RawTable(source, pd.DataFrame(rows, columns=["TwoTheta", "Intensity"]), tuple(numbers), warnings)


def _decode(payload: bytes) -> tuple[str, str]:
    if payload.startswith((b"\xff\xfe", b"\xfe\xff")):
        return payload.decode("utf-16"), "utf-16"
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return payload.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise DataError("无法识别文件编码。")


def _rows(content: str, delimiter: str, first_line: int):
    if delimiter == "whitespace":
        return [(n, line.split()) for n, line in enumerate(content.splitlines(), first_line)
                if line.strip()]
    reader = csv.reader(io.StringIO(content, newline=""), delimiter=delimiter, strict=True)
    rows = []
    start = 1
    for row in reader:
        if row and (len(row) > 1 or row[0].strip()):
            if start != reader.line_num:
                raise DataError(f"第 {first_line + start - 1} 行包含跨行字段。")
            rows.append((first_line + start - 1, row))
        start = reader.line_num + 1
    return rows


def _is_number(token: str) -> bool:
    try:
        float(token)
    except ValueError:
        return False
    return True


class TextImporter:
    id = "delimited-text"

    def matches(self, path: Path) -> bool:
        return path.suffix.lower() in {".txt", ".csv"}

    def read(self, path: Path, *, header: bool | None = None,
             delimiter: str | None = None, start_line: int = 1) -> RawTable:
        path = Path(path).resolve(strict=True)
        if not self.matches(path):
            raise DataError("请选择 TXT 或 CSV 文件。")
        payload = path.read_bytes()
        try:
            content, encoding = _decode(payload)
        except UnicodeError as error:
            raise DataError("文件编码损坏。") from error
        if type(start_line) is not int or start_line < 1:
            raise DataError("起始行必须是从 1 开始的整数。")
        if content.startswith("CSStudioFile,ID_CV,"):
            if start_line != 1:
                raise DataError("专用仪器格式使用自身的数据区标记，请将起始行恢复为 1。")
            from .corrtest_import import read_corrtest
            return read_corrtest(path,payload,content,encoding)
        if re.search(r'^\s*\*FILE_TYPE\s+"RAS_RAW"\s*$', content, re.MULTILINE):
            if start_line != 1:
                raise DataError("专用仪器格式使用自身的数据区标记，请将起始行恢复为 1。")
            return _smartlab(path, payload, content, encoding)
        if start_line > 1:
            lines = io.StringIO(content, newline="").readlines()
            if start_line > len(lines) or not lines[start_line - 1].strip():
                raise DataError("所选起始行为空或超出文件范围。")
            content = "".join(lines[start_line - 1:])
        if delimiter is None:
            # Prefer the first record's explicit separator over whitespace.
            first = next((line for line in content.splitlines() if line.strip()), "")
            # csv.Sniffer can misclassify a header with spaces. Compare explicit
            # separators outside quoted fields, keeping tabs for instrument TXT.
            quoted = False
            separators = dict.fromkeys((",", ";", "\t"), 0)
            for character in first:
                if character == '"':
                    quoted = not quoted
                elif not quoted and character in separators:
                    separators[character] += 1
            delimiter = max(separators, key=separators.get) if any(separators.values()) else "whitespace"
        try:
            rows = _rows(content, delimiter, start_line)
        except csv.Error as error:
            raise DataError(f"分隔文本无效：{error}") from error
        if not rows or len(rows[0][1]) < 2:
            raise DataError("数据至少需要两列。")
        width = len(rows[0][1])
        for line, row in rows:
            if len(row) != width:
                raise DataError(f"第 {line} 行有 {len(row)} 列，预期 {width} 列。")
        if header is None:
            # A first row containing a numeric cell or an empty field is data.
            header = all(cell.strip() and not _is_number(cell) for cell in rows[0][1])
        headings = rows[0][1] if header else [f"Column {index + 1}" for index in range(width)]
        data_rows = rows[1:] if header else rows
        if not data_rows:
            raise DataError("文件没有数据行。")
        source = Source(path, hashlib.sha256(payload).hexdigest(), encoding,
                        delimiter, header, self.id, start_line=start_line)
        frame = pd.DataFrame([row for _, row in data_rows], columns=headings)
        return RawTable(source, frame, tuple(line for line, _ in data_rows))
