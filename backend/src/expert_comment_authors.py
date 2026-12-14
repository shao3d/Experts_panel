"""Verified personal Telegram author IDs for expert comment attribution.

Posts store the channel formula ``channel<id>`` while comments usually store the
bare ``<id>``. For most channels that bare id is the channel bot and replies
come from the same id, but a handful of experts write from a personal Telegram
account. Only the five expert channels below have evidence-backed personal IDs;
for every other channel the author's comments have ``author_id=NULL`` (or the
channel id), so guessing is forbidden.

The evidence fields are pointers into the read-only dev corpus: the post where
the expert explicitly says they comment under the channel and the comment that
matches the verified personal account.
"""
from __future__ import annotations

from typing import Final, TypedDict


class VerifiedAuthor(TypedDict):
    author_ids: tuple[str, ...]
    author_name: str
    evidence_source_key: str
    evidence_comment_id: int
    evidence_note: str


VERIFIED_PERSONAL_AUTHORS: Final[dict[str, VerifiedAuthor]] = {
    "neuraldeep": {
        "author_ids": ("809532582",),
        "author_name": "Valerii Kovalskii",
        "evidence_source_key": "neuraldeep:1680",
        "evidence_comment_id": 6522,
        "evidence_note": "Потом я еще пару часов редачу в канале пост",
    },
    "glebkudr": {
        "author_ids": ("80508488",),
        "author_name": "Gleb Kudryavtcev",
        "evidence_source_key": "glebkudr:442",
        "evidence_comment_id": 80812,
        "evidence_note": "Напиши пост про свой редактор на форум, крутой проект. А я в канале пошарю",
    },
    "ostrikov": {
        "author_ids": ("568519460",),
        "author_name": "Алексей Остриков",
        "evidence_source_key": "ostrikov:44",
        "evidence_comment_id": 55605,
        "evidence_note": "а, ты про cli - я про их приложение в посте писал..",
    },
    "llm_under_hood": {
        "author_ids": ("65341407",),
        "author_name": "Rinat Abdullin",
        "evidence_source_key": "llm_under_hood:937",
        "evidence_comment_id": 197071,
        "evidence_note": "Я поделился в комментариях скриншотом, как и обещал в посте.",
    },
    "rodion_mostovoy": {
        "author_ids": ("190355283",),
        "author_name": "Rodion Mostovoi",
        "evidence_source_key": "rodion_mostovoy:176",
        "evidence_comment_id": 122149,
        "evidence_note": "Следите за каналом, буду постепенно делиться подходами.",
    },
}


def normalize_channel_author_id(
    post_author_id: str | None, channel_id: str | None
) -> str | None:
    """Return a bare author id, falling back to the channel id when needed.

    The ``channel`` prefix is stripped only at the start of the string, and an
    empty post author id falls back to ``channel_id``. Empty values become
    ``None`` so callers never compare against a blank identifier.
    """
    value = post_author_id
    if value is None or str(value) == "":
        value = channel_id
    if value is None:
        return None
    text = str(value).strip()
    if text.startswith("channel"):
        text = text[len("channel"):]
    return text or None


def verified_personal_author_ids(expert_id: str) -> tuple[str, ...]:
    """Return evidence-backed personal comment author ids for one expert."""
    entry = VERIFIED_PERSONAL_AUTHORS.get(expert_id)
    return tuple(entry["author_ids"]) if entry else ()


def author_ids_for_post(
    expert_id: str,
    post_author_id: str | None,
    channel_id: str | None,
) -> tuple[str, ...]:
    """Return the channel author id plus verified personal ids, deduplicated.

    Order is stable: the post's channel author first, then personal ids. This
    keeps one comparison set for both the SQL window and post-filter checks.
    """
    ids: list[str] = []
    channel_author_id = normalize_channel_author_id(post_author_id, channel_id)
    candidates = (channel_author_id, *verified_personal_author_ids(expert_id))
    for candidate in candidates:
        if candidate and candidate not in ids:
            ids.append(candidate)
    return tuple(ids)


def is_author_comment(
    expert_id: str,
    comment_author_id: str | None,
    post_author_id: str | None,
    channel_id: str | None,
) -> bool:
    """Whether a comment came from the post author (channel or personal id)."""
    normalized = normalize_channel_author_id(comment_author_id, None)
    if not normalized:
        return False
    return normalized in author_ids_for_post(expert_id, post_author_id, channel_id)
