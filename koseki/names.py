"""Romanised-name normalisation for scoring, and kana -> Hepburn for the pipeline.

Scoring rule (decision 2026-11-10, "score readings leniently"): a predicted name is right if,
after `norm()`, it equals the truth; otherwise an LLM grader decides whether the truth is a valid
reading of the predicted Japanese name (cached in eval/name_judgments.json).
"""
from __future__ import annotations

import re
import sys
import unicodedata

# Kunrei/Nihon-shiki and wāpuro spellings -> one canonical (Hepburn-ish, no long vowels) form.
_CANON = [
    (r"sy([aeiou])", r"sh\1"), (r"ty([aeiou])", r"ch\1"), (r"zy([aeiou])", r"j\1"), (r"jy([aeiou])", r"j\1"),
    (r"si", "shi"), (r"ti", "chi"), (r"tu", "tsu"), (r"hu", "fu"), (r"zi", "ji"), (r"di", "ji"), (r"du", "zu"),
    (r"shhi", "shi"), (r"chhi", "chi"), (r"tsuu", "tsu"),
    (r"ou", "o"), (r"oo", "o"), (r"uu", "u"), (r"aa", "a"), (r"ii", "i"), (r"ee", "e"),
    (r"wo", "o"), (r"we", "e"), (r"wi", "i"), (r"ye", "e"),     # archaic kana ヲ ヱ ヰ
    (r"m([bmp])", r"n\1"),                         # Shimbashi / Shinbashi
    (r"n'", "n"),
]


def norm(name: str | None) -> str:
    """Lowercase ASCII letters only, with romanisation variants folded together."""
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z' ]", "", s)
    s = " ".join(s.split())
    for a, b in _CANON:
        s = re.sub(a, b, s)
    return s.replace("'", "")


def split_name(full: str | None) -> tuple[str, str]:
    """'Heiichi Yano' -> ('heiichi', 'yano') normalised; a single token is a given name."""
    toks = norm(full).split()
    if not toks:
        return "", ""
    if len(toks) == 1:
        return toks[0], ""
    return " ".join(toks[:-1]), toks[-1]


# --- kana -> Hepburn (for the pipeline's katakana names) -------------------------------------
_K = {
    "ア": "a", "イ": "i", "ウ": "u", "エ": "e", "オ": "o", "カ": "ka", "キ": "ki", "ク": "ku", "ケ": "ke", "コ": "ko",
    "サ": "sa", "シ": "shi", "ス": "su", "セ": "se", "ソ": "so", "タ": "ta", "チ": "chi", "ツ": "tsu", "テ": "te",
    "ト": "to", "ナ": "na", "ニ": "ni", "ヌ": "nu", "ネ": "ne", "ノ": "no", "ハ": "ha", "ヒ": "hi", "フ": "fu",
    "ヘ": "he", "ホ": "ho", "マ": "ma", "ミ": "mi", "ム": "mu", "メ": "me", "モ": "mo", "ヤ": "ya", "ユ": "yu",
    "ヨ": "yo", "ラ": "ra", "リ": "ri", "ル": "ru", "レ": "re", "ロ": "ro", "ワ": "wa", "ヰ": "i", "ヱ": "e",
    "ヲ": "o", "ン": "n", "ガ": "ga", "ギ": "gi", "グ": "gu", "ゲ": "ge", "ゴ": "go", "ザ": "za", "ジ": "ji",
    "ズ": "zu", "ゼ": "ze", "ゾ": "zo", "ダ": "da", "ヂ": "ji", "ヅ": "zu", "デ": "de", "ド": "do", "バ": "ba",
    "ビ": "bi", "ブ": "bu", "ベ": "be", "ボ": "bo", "パ": "pa", "ピ": "pi", "プ": "pu", "ペ": "pe", "ポ": "po",
    "ヴ": "vu", "ー": "",
}
_SMALL = {"ャ": "ya", "ュ": "yu", "ョ": "yo"}


def kana_to_hepburn(kana: str) -> str:
    s = "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in kana)  # hiragana -> katakana
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "ッ":
            nxt = _K.get(s[i + 1], "") if i + 1 < len(s) else ""
            out.append("t" if nxt.startswith("ch") else nxt[:1])
        elif c in _SMALL and out:
            base = out.pop()[:-1]                      # キ+ョ: "ki" -> "k" + "yo"; シ+ュ: "sh" + "u"
            out.append(base + (_SMALL[c][1] if base.endswith(("sh", "ch", "j")) else _SMALL[c]))
        elif c in _K:
            out.append(_K[c])
        else:
            out.append(c)
        i += 1
    r = "".join(out)
    r = re.sub(r"ou|oo", "o", r).replace("uu", "u")   # translator style: Jutaro, Kyujiro (no long vowels)
    return r[:1].upper() + r[1:]


if __name__ == "__main__":
    for a in sys.argv[1:]:
        print(a, "->", kana_to_hepburn(a))
