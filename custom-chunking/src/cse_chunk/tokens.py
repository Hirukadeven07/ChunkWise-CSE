"""Counting tokens and splitting text into sentences.

Tokens are estimated from words (about 1.3 tokens per English word for the tokenizers of the
small models we use). It is quick, needs no model files, and is the same for every strategy, so
the comparison between them is fair. A real tokenizer can replace count_tokens later.
"""

from __future__ import annotations

import math
import re

TOKENS_PER_WORD = 1.3

# A sentence ends at . ! or ? followed by a space and a capital letter, a quote or a bracket.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[A-Z])")
# Words that end in a full stop without ending the sentence ("Rs. Mn", "Mr. Perera").
_ABBREVIATIONS = {"rs", "mr", "mrs", "ms", "dr", "prof", "no", "nos", "co", "ltd", "pvt", "plc", "inc",
                  "st", "vs", "viz", "eg", "ie", "etc", "mn", "bn", "approx", "fig", "jan", "feb",
                  "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec"}


def count_tokens(text: str) -> int:
    words = len(text.split())
    return math.ceil(words * TOKENS_PER_WORD) if words else 0


def words_for_tokens(tokens: int) -> int:
    """How many words make about the given number of tokens (at least one)."""
    return max(1, int(tokens / TOKENS_PER_WORD))


def split_sentences(text: str) -> list[str]:
    pieces = [p for p in _SENTENCE_END.split(text.strip()) if p]
    sentences: list[str] = []
    for piece in pieces:
        if sentences and _ends_with_abbreviation(sentences[-1]):
            sentences[-1] = f"{sentences[-1]} {piece}"
        else:
            sentences.append(piece)
    return sentences


def has_numbers(text: str) -> bool:
    return bool(re.search(r"\d", text))


def _ends_with_abbreviation(sentence: str) -> bool:
    last = sentence.rsplit(None, 1)[-1].rstrip(".").replace(".", "").lower()
    return last in _ABBREVIATIONS or len(last) == 1  # also initials such as "A. B. Perera"
