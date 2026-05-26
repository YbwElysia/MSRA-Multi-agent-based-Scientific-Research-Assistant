"""In-process cancellation helpers for background agent tasks."""

import asyncio


_PIPELINE_TASKS_BY_PAPER: dict[int, asyncio.Task] = {}


def register_pipeline_task(paper_id: int, task: asyncio.Task) -> None:
    _PIPELINE_TASKS_BY_PAPER[paper_id] = task


def unregister_pipeline_task(paper_id: int, task: asyncio.Task) -> None:
    if _PIPELINE_TASKS_BY_PAPER.get(paper_id) is task:
        _PIPELINE_TASKS_BY_PAPER.pop(paper_id, None)


def cancel_pipeline_for_paper(paper_id: int) -> bool:
    task = _PIPELINE_TASKS_BY_PAPER.get(paper_id)
    if not task or task.done():
        return False
    task.cancel()
    return True
