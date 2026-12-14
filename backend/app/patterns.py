"""When are two mistakes "the same kind of mistake"? Used within a call (repeat reminders, the
summary) and across calls (30-day history, progress).

The feedback model names each mistake's general pattern in `rule` ("for + duration, not since"),
but the wording drifts between calls, so matching is fuzzy: same type, and one name's words contain
the other's or mostly overlap.
"""
import re

IMPACT_ORDER = {"high": 0, "medium": 1, "low": 2}


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9'+ ]+", " ", text.lower()).split())


def mistake_key(m: dict) -> str:
    """Exact key: the model's general `rule` name, else type + correction."""
    if m.get("rule"):
        return "rule:" + _norm(m["rule"])
    return f"{m.get('type', 'other')}:{_norm(m.get('corrected', ''))}"


_FILLER_WORDS = {"+", "vs", "not", "a", "an", "the", "of", "with", "use", "and", "or", "instead"}


def _rule_words(m: dict) -> frozenset[str]:
    return frozenset(_norm(m.get("rule") or m.get("corrected", "")).split()) - _FILLER_WORDS


def same_pattern(a: dict, b: dict) -> bool:
    """Rule names vary a little between turns ("since + duration, not for" vs "since + duration").
    Same pattern = same mistake type, and one name's words contain the other's, or most overlap."""
    if a.get("type") != b.get("type"):
        return False
    wa, wb = _rule_words(a), _rule_words(b)
    if not wa or not wb:
        return mistake_key(a) == mistake_key(b)
    return wa <= wb or wb <= wa or len(wa & wb) / len(wa | wb) >= 0.6


def group_patterns(mistakes: list[dict]) -> list[tuple[dict, list[dict]]]:
    """Group mistakes by pattern, keeping input order inside each group. Returns
    [(first mistake of the pattern, [all its mistakes]), ...] in order of first appearance."""
    groups: list[tuple[dict, list[dict]]] = []
    for m in mistakes:
        for first, members in groups:
            if same_pattern(m, first):
                members.append(m)
                break
        else:
            groups.append((m, [m]))
    return groups
