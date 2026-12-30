#!/usr/bin/env python3
"""Report common template-like shapes in Chinese prose without rewriting it."""

from __future__ import annotations

import argparse
import collections
import re
import statistics
import sys
from pathlib import Path


PHRASE_GROUPS = {
    "聊天痕迹": (
        "作为一个AI",
        "作为一个 AI",
        "希望这对你有帮助",
        "希望这对您有帮助",
        "希望以上内容",
        "让我们一起来看看",
    ),
    "洞察路标": (
        "值得注意的是",
        "需要指出的是",
        "更深层次",
        "更微妙的是",
        "还有一层",
        "真正的问题是",
        "从某种意义上说",
        "归根结底",
    ),
    "模糊归因": (
        "专家认为",
        "研究表明",
        "数据显示",
        "行业报告显示",
        "业内人士认为",
    ),
    "商业或模型黑话": (
        "赋能",
        "抓手",
        "底层逻辑",
        "顶层设计",
        "认知跃迁",
        "价值释放",
        "降本增效",
        "内容矩阵",
        "全链路",
        "组合拳",
        "打开想象空间",
    ),
    "宣传式表达": (
        "至关重要",
        "令人叹为观止",
        "充满活力的",
        "丰富的文化遗产",
        "革命性的",
        "颠覆性的",
        "未来可期",
        "前景光明",
    ),
}

OPENING_PATTERNS = (
    re.compile(r"(?:^|[。！？\n])\s*在当今[^。！？\n]{0,24}"),
    re.compile(r"(?:^|[。！？\n])\s*随着[^。！？\n]{0,20}的发展"),
    re.compile(r"(?:^|[。！？\n])\s*众所周知"),
)

PIVOT_PATTERNS = (
    re.compile(r"(?:并)?不是[^。！？；!?;\n]{1,80}?(?:而是|更是|，是)"),
    re.compile(r"不(?:只(?:是)?|仅(?:是)?|单(?:是)?)[^。！？；!?;\n]{1,80}?更是"),
    re.compile(r"并非[^。！？\n]{1,80}而是"),
    re.compile(r"不在于[^。！？\n]{1,80}而在于"),
    re.compile(r"与其说[^。！？\n]{1,80}(?:不如说|倒不如|毋宁)"),
    re.compile(r"看似[^。！？\n]{1,80}(?:其实|实际|实则)"),
    re.compile(r"你以为[^。！？\n]{1,80}(?:其实|结果|后来)"),
)

CONJUNCTIONS = (
    "因为",
    "所以",
    "但是",
    "然而",
    "同时",
    "此外",
    "因此",
    "并且",
    "不仅",
)

REPEATED_OPENERS = (
    "首先",
    "其次",
    "最后",
    "其实",
    "不过",
    "当然",
    "所以",
    "但是",
    "此外",
    "值得注意的是",
)


def read_text(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return Path(path).read_text(encoding="utf-8")


def mask_non_prose(text: str) -> str:
    def preserve_lines(match: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", match.group())

    masked = re.sub(r"```.*?```", preserve_lines, text, flags=re.DOTALL)
    masked = re.sub(r"`[^`\n]+`", preserve_lines, masked)
    masked = re.sub(r"https?://\S+", preserve_lines, masked)
    masked = re.sub(
        r"\A---[ \t]*\r?\n.*?^---[ \t]*(?=\r?$)",
        preserve_lines,
        masked,
        count=1,
        flags=re.DOTALL | re.MULTILINE,
    )
    return masked


def han_count(text: str) -> int:
    return len(re.findall(r"[\u3400-\u9fff]", text))


def line_number(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def excerpt(text: str, width: int = 42) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    return compact if len(compact) <= width else compact[:width] + "…"


def sentence_lengths(text: str) -> list[int]:
    sentences = re.split(r"[。！？!?]+", text)
    return [han_count(sentence) for sentence in sentences if han_count(sentence) >= 3]


def prose_paragraphs(text: str) -> list[tuple[int, str]]:
    paragraphs = []
    for match in re.finditer(r"(?:^|\n\s*\n)(.*?)(?=\n\s*\n|\Z)", text, flags=re.DOTALL):
        value = match.group(1).strip()
        value = re.sub(r"^(?:#{1,6}|[-*+] |\d+[.)、] )\s*", "", value)
        if han_count(value) >= 8:
            paragraphs.append((match.start(1), value))
    return paragraphs


def add_phrase_warnings(text: str, warnings: list[str]) -> None:
    for label, phrases in PHRASE_GROUPS.items():
        hits = []
        for phrase in phrases:
            for match in re.finditer(re.escape(phrase), text):
                hits.append((match.start(), phrase))
        if hits:
            hits.sort()
            samples = "、".join(dict.fromkeys(phrase for _, phrase in hits[:6]))
            lines = "、".join(str(line_number(text, position)) for position, _ in hits[:6])
            warnings.append(f"{label} {len(hits)} 处，第 {lines} 行出现 {samples}。请结合语境判断。")


def add_pattern_warnings(text: str, warnings: list[str]) -> None:
    openings = [match for pattern in OPENING_PATTERNS for match in pattern.finditer(text)]
    if openings:
        samples = "；".join(
            f"第 {line_number(text, match.start())} 行“{excerpt(match.group())}”"
            for match in openings[:4]
        )
        warnings.append(f"发现 {len(openings)} 处套话式开场。{samples}")

    pivots = [match for pattern in PIVOT_PATTERNS for match in pattern.finditer(text)]
    if pivots:
        pivots.sort(key=lambda match: match.start())
        samples = "；".join(
            f"第 {line_number(text, match.start())} 行“{excerpt(match.group())}”"
            for match in pivots[:4]
        )
        warnings.append(
            f"发现 {len(pivots)} 处否定转折或递进。复核各部分是否提供实质信息；只有铺垫时，直接写结论。{samples}"
        )


def add_rhythm_warnings(text: str, warnings: list[str]) -> None:
    total_han = han_count(text)
    lengths = sentence_lengths(text)
    if len(lengths) >= 10 and statistics.mean(lengths) > 0:
        cv = statistics.pstdev(lengths) / statistics.mean(lengths)
        if cv < 0.34:
            warnings.append(
                f"{len(lengths)} 个句子的长度较整齐，变异系数为 {cv:.2f}。检查是否一直按同一节拍写作。"
            )

    conjunction_hits = sum(text.count(term) for term in CONJUNCTIONS)
    if total_han >= 500 and conjunction_hits * 1000 / total_han > 9:
        warnings.append(
            f"连词密度约为每千汉字 {conjunction_hits * 1000 / total_han:.0f} 个。检查它们标示的逻辑关系是否成立，保留有实际作用的衔接。"
        )

    paragraphs = prose_paragraphs(text)
    streak = []
    for position, paragraph in paragraphs:
        is_short_single = han_count(paragraph) <= 26 and len(sentence_lengths(paragraph)) <= 1
        if is_short_single:
            streak.append((position, paragraph))
            if len(streak) == 4:
                first = streak[0]
                warnings.append(
                    f"从第 {line_number(text, first[0])} 行起连续出现短促单句段，检查是否形成统一鼓点。"
                )
                break
        else:
            streak = []

    opener_counts = collections.Counter()
    opener_positions = {}
    for position, paragraph in paragraphs:
        for opener in REPEATED_OPENERS:
            if paragraph.startswith(opener):
                opener_counts[opener] += 1
                opener_positions.setdefault(opener, position)
    repeated = [(opener, count) for opener, count in opener_counts.items() if count >= 3]
    if repeated:
        details = "、".join(f"{opener} {count} 次" for opener, count in repeated)
        first = min(opener_positions[opener] for opener, _ in repeated)
        warnings.append(f"第 {line_number(text, first)} 行附近开始出现重复段落开场。{details}。")


def add_format_warnings(text: str, warnings: list[str]) -> None:
    emoji_markers = re.findall(r"(?m)^\s*[✅❌🎯📌💡🚀⚡🔥]\s*", text)
    if len(emoji_markers) >= 3:
        warnings.append(f"发现 {len(emoji_markers)} 个 emoji 列表标记。确认它们符合平台语境，而非代替结构。")

    bold_labels = re.findall(r"(?m)^\s*(?:[-*+]\s*)?\*\*[^*\n]{1,24}\*\*[：:]", text)
    if len(bold_labels) >= 4:
        warnings.append(f"发现 {len(bold_labels)} 个“粗体标签加冒号”条目，可能形成模板化内联列表。")

    colons = text.count("：") + text.count(":")
    dashes = len(re.findall(r"—+", text))
    total_han = han_count(text)
    if total_han >= 400 and colons >= max(6, total_han // 120):
        warnings.append(f"冒号共 {colons} 处。检查是否反复用提示标签代替自然句子。")
    if total_han >= 400 and dashes >= max(5, total_han // 180):
        warnings.append(f"破折号共 {dashes} 处。结合句意复核其停顿、插入说明或强调是否必要。")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="分析中文文本中的模板化形状；只提供人工复核线索，不判断文本是否由 AI 生成。"
    )
    parser.add_argument("path", help="Markdown 或文本文件路径；使用 - 从标准输入读取")
    args = parser.parse_args()

    try:
        source = read_text(args.path)
    except (OSError, UnicodeError) as error:
        print(f"无法读取稿件：{error}", file=sys.stderr)
        return 2

    prose = mask_non_prose(source)
    total_han = han_count(prose)
    if total_han == 0:
        print("没有检测到中文正文。", file=sys.stderr)
        return 2

    warnings: list[str] = []
    add_phrase_warnings(prose, warnings)
    add_pattern_warnings(prose, warnings)
    add_rhythm_warnings(prose, warnings)
    add_format_warnings(prose, warnings)

    print(f"汉字数 {total_han}")
    print(f"复核提醒 {len(warnings)}")
    if warnings:
        for item in warnings:
            print(f"- {item}")
    else:
        print("未发现本检查器覆盖的明显模板化形状。")
    print("\n这些提醒不等于 AI 检测结果。请按文体、平台和作者意图人工判断。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
