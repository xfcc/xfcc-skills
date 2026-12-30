#!/usr/bin/env python3
"""按原稿行号列出值得再读的地方。只读 UTF-8 文本，不改稿。"""

import argparse
import re
import sys
from collections import defaultdict
from itertools import groupby
from pathlib import Path

HAN = re.compile(r"[㐀-䶿一-鿿𠀀-𪛟]")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
INLINE = re.compile(r"(`+)[^`]*?\1|\]\([^)]*\)|https?://[^\s，。！？]+")
SENTENCE = re.compile(r"[^。！？!?\n]+")
# 问题和词例放在一起，便于按自己的用语调整。
QUESTIONS = {
    "这句铺垫能省吗": r"值得注意的是|需要指出的是|不难发现|毋庸置疑|众所周知|在当今|随着.{0,26}?的发展",
    "读者能查到出处吗": r"有消息称|据不完全统计|专家(?:普遍)?认为|研究(?:显示|表明)|数据显示|业内人士",
    "能说出谁做了什么吗": r"赋能|拉通|协同增效|闭环管理|抓手|降本增效|提质增效|底层逻辑|全链路",
    "这份肯定有多少依据": r"颠覆性|革命性|无与伦比|划时代|至关重要|必将|前所未有",
    "这句话属于正文吗": r"作为(?:一个|一名)?\s*(?:AI|人工智能)|希望(?:以上|这对)|让我们一起",
    "转折前后各说清了什么": (
        r"(?:不是|并非|不在于).{1,70}?(?:而是|而在于|更是)"
        r"|不(?:仅|只|单).{1,70}?(?:更是|而且)|与其说.{1,70}?不如说|看似.{1,70}?(?:其实|实则)"
    ),
}
RULES = [(question, re.compile(pattern)) for question, pattern in QUESTIONS.items()]


def prose_lines(source):
    """保留空行作为段落边界。围栏必须用相同字符、足够长度的标记闭合。"""
    lines = source.lstrip("\ufeff").splitlines()
    start = 0
    if lines and lines[0].rstrip() == "---":
        start = next((i + 1 for i in range(1, len(lines))
                      if lines[i].rstrip() in ("---", "...")), 0)
    closing = None
    for number, line in enumerate(lines[start:], start + 1):
        if closing:
            if closing.fullmatch(line):
                closing = None
            continue
        marker = FENCE.match(line)
        if marker:
            token = marker[1]
            closing = re.compile(r" {0,3}%s{%d,}\s*" % (token[0], len(token)))
            yield number, ""
            continue
        yield number, INLINE.sub(" ", line).strip()


def review(rows, size):
    hits = defaultdict(list)
    patterns = defaultdict(list)
    lengths = []
    for line_no, line in rows:
        if not HAN.search(line):
            continue
        for part in SENTENCE.findall(line):
            length = len(HAN.findall(part))
            if not length:
                continue
            lengths.append((line_no, length))
            for question, regex in RULES:
                for match in regex.finditer(part):
                    hits[question].append((line_no, match[0]))
        for label, pattern in (
            ("列表图标", r"^(?:[-*+]\s*)?[\U0001f300-\U0001faff✅❌]"),
            ("加粗小标题", r"^(?:[-*+]\s*)?\*\*[^*]+\*\*\s*[：:]"),
            ("冒号", r"[：:]"),
            ("破折号", r"—+"),
            ("连接词", r"然而|同时|因此|此外|所以|但是|而且|于是|并且"),
        ):
            patterns[label].extend(line_no for _ in re.finditer(pattern, line))

    for question, matches in hits.items():
        examples = "、".join(f"第{n}行「{word[:26]}{'…' if len(word) > 26 else ''}」"
                             for n, word in matches[:3])
        yield f"{question}？共 {len(matches)} 处，{examples}。"

    for label, positions in patterns.items():
        if label in ("列表图标", "加粗小标题"):
            frequent = len(positions) >= 3
        else:
            limit = 12 if label == "连接词" else 8
            frequent = size >= 300 and len(positions) * 1000 >= limit * size
        if frequent:
            yield f"第{positions[0]}行起，{label}共 {len(positions)} 处。读一遍，留意停顿和层次。"

    starters = defaultdict(list)
    run = []
    for has_text, group in groupby(rows, key=lambda row: bool(row[1])):
        if not has_text:
            continue
        block = list(group)
        first = block[0][0]
        paragraph = "".join(value for _, value in block)
        letters = HAN.findall(paragraph)
        if len(letters) >= 4:
            starters["".join(letters[:2])].append(first)
        if 4 <= len(letters) <= 24 and sum(bool(HAN.search(s)) for s in SENTENCE.findall(paragraph)) == 1:
            run.append(first)
            if len(run) == 4:
                yield f"第{run[0]}行起有连续四个短句独立成段。这里需要这么多次停顿吗？"
        else:
            run.clear()
    for word, numbers in starters.items():
        if len(numbers) >= 3:
            yield f"第{numbers[0]}行起，有 {len(numbers)} 段以「{word}」开头。重复是有意的吗？"

    # 用连续八句的字数跨度找局部节奏，避免全篇平均值掩盖一小段重复。
    for i in range(len(lengths) - 7):
        window = [n for _, n in lengths[i:i + 8]]
        if min(window) >= 4 and max(window) - min(window) <= max(3, min(window) // 3):
            yield f"第{lengths[i][0]}行起连续八句长度相近。朗读时留意节奏。"
            break


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("draft", help="稿件路径，或用 - 读取标准输入")
    args = cli.parse_args()
    try:
        data = sys.stdin.buffer.read() if args.draft == "-" else Path(args.draft).read_bytes()
        rows = list(prose_lines(data.decode("utf-8-sig")))
    except (OSError, UnicodeError) as error:
        cli.error(f"请检查路径和 UTF-8 编码。{error}")
    size = sum(len(HAN.findall(line)) for _, line in rows)
    if not size:
        cli.error("没有检测到中文正文。")
    notes = list(review(rows, size))
    print(f"汉字数 {size}\n复核提醒 {len(notes)}")
    for note in notes:
        print("-", note)
    print("提示仅供回读。请结合上下文决定是否修改。")


if __name__ == "__main__":
    main()
