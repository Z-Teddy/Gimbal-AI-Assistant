#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : parser.py
@Author  : Z-Teddy
@Brief   : v5.0 mock 语义理解通用文本工具
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import re
from typing import Iterable, Tuple


_PUNCTUATION_RE = re.compile(
    r"<\|.*?\|>|[\s,，。！？!?.、；;:：\"'“”‘’（）()【】\[\]/\\-]+"
)


def normalize_text(text: str) -> str:
    if not isinstance(text, str):
        return ""
    return _PUNCTUATION_RE.sub("", text.strip().lower())


def _has_forbidden_prefix(
    normalized: str,
    index: int,
    forbidden_prefixes: Iterable[str],
) -> bool:
    return any(
        normalized[max(0, index - len(prefix)):index] == prefix
        for prefix in forbidden_prefixes
    )


def find_matches(
    text: str,
    phrases: Iterable[str],
    *,
    forbidden_prefixes: Iterable[str] = (),
    forbidden_following_chars: str = "",
) -> Tuple[str, ...]:
    normalized = normalize_text(text)
    matches = []

    for phrase in phrases:
        start = 0
        while True:
            index = normalized.find(phrase, start)
            if index < 0:
                break

            next_index = index + len(phrase)
            next_char = normalized[next_index:next_index + 1]
            if forbidden_prefixes and _has_forbidden_prefix(
                normalized,
                index,
                forbidden_prefixes,
            ):
                start = index + 1
                continue
            if forbidden_following_chars and next_char and next_char in forbidden_following_chars:
                start = index + 1
                continue

            matches.append(phrase)
            break

    return tuple(matches)
