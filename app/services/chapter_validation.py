"""Chapter validation.

PUT /{id}/chapters replaces the whole chapter list and calls this validator before
anything is written: a request that fails validation changes nothing (the old list
survives), which the tests assert explicitly.

This is also the integration point announced in the README: when the shared chapter
validation service of the podcast module ships, `validate_chapters` delegates to it
and keeps the same `(errors, normalised)` contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MAX_CHAPTERS = 60
MAX_CHAPTER_TITLE = 200
MAX_CHAPTER_SUMMARY = 500


@dataclass(frozen=True)
class ChapterError:
    index: int
    code: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {"index": self.index, "code": self.code, "message": self.message}


def validate_chapters(
    chapters: list[Any],
    *,
    duration_seconds: int | None = None,
) -> list[ChapterError]:
    """Return every problem found; an empty list means the list is valid.

    Rules:
      1. at most MAX_CHAPTERS entries, positions are assigned by the server;
      2. start_seconds >= 0 and end_seconds > start_seconds;
      3. entries must not overlap and must be strictly increasing;
      4. when the episode declares duration_seconds, no chapter may end after it;
      5. title must be non-blank and <= 200 characters, summary <= 500.
    """
    errors: list[ChapterError] = []

    if len(chapters) > MAX_CHAPTERS:
        errors.append(
            ChapterError(
                index=-1,
                code="too_many_chapters",
                message="章节数不得超过 " + str(MAX_CHAPTERS) + " 条，实际 " + str(len(chapters)),
            )
        )
        return errors

    previous_end = -1
    for index, chapter in enumerate(chapters):
        title = (chapter.title or "").strip()
        if not title:
            errors.append(ChapterError(index, "chapter_title_blank", "章节标题不能为空"))
        elif len(title) > MAX_CHAPTER_TITLE:
            errors.append(
                ChapterError(index, "chapter_title_too_long", "章节标题不得超过 200 字符")
            )
        if chapter.start_seconds < 0:
            errors.append(ChapterError(index, "chapter_start_negative", "起始秒不能为负"))
        if chapter.end_seconds <= chapter.start_seconds:
            errors.append(
                ChapterError(index, "chapter_range_invalid", "结束秒必须大于起始秒")
            )
        if chapter.start_seconds < previous_end:
            errors.append(
                ChapterError(
                    index,
                    "chapter_overlap",
                    "章节与上一条重叠：start " + str(chapter.start_seconds) + " < previous end " + str(previous_end),
                )
            )
        if duration_seconds is not None and chapter.end_seconds > duration_seconds:
            errors.append(
                ChapterError(
                    index,
                    "chapter_out_of_range",
                    "章节结束秒超出节目时长 " + str(duration_seconds) + " 秒",
                )
            )
        if chapter.summary is not None and len(chapter.summary) > MAX_CHAPTER_SUMMARY:
            errors.append(
                ChapterError(index, "chapter_summary_too_long", "章节摘要不得超过 500 字符")
            )
        previous_end = max(previous_end, chapter.end_seconds)

    return errors
