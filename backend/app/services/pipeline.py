"""Research task pipelines and persistence."""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.graph import run_pipeline
from app.agents.state import ResearchState
from app.agents.trace_logger import TraceLogger
from app.models.entities import AgentTask, Artifact, Paper, TaskStatus
from app.services.ppt_export import export_pptx

ARTIFACT_STATE_KEYS = {
    "understanding": "understanding",
    "implementation": "implementation_notes",
    "code": "code_skeleton",
    "presentation": "presentation",
}
PIPELINE_TIMEOUT_SECONDS = 900


async def _paper_exists(db: AsyncSession, paper_id: int) -> bool:
    result = await db.execute(select(Paper.id).where(Paper.id == paper_id))
    return result.scalar_one_or_none() is not None


async def _task_exists(db: AsyncSession, task_id: int) -> bool:
    result = await db.execute(select(AgentTask.id).where(AgentTask.id == task_id))
    return result.scalar_one_or_none() is not None


async def _persist_traces(db: AsyncSession, task_id: int, traces: list[dict]) -> None:
    if not await _task_exists(db, task_id):
        return

    logger = TraceLogger(db, task_id)
    for t in traces:
        await logger.log(
            agent_name=t.get("agent", "Unknown"),
            action=t.get("action", "step"),
            thought=t.get("thought"),
            tool_calls=t.get("tool_calls"),
            output_summary=t.get("output"),
        )


async def _upsert_artifact(
    db: AsyncSession,
    paper_id: int,
    artifact_type: str,
    title: str,
    content: str,
    meta: dict | None = None,
) -> None:
    if not await _paper_exists(db, paper_id):
        return

    result = await db.execute(
        select(Artifact).where(
            Artifact.paper_id == paper_id,
            Artifact.artifact_type == artifact_type,
        )
    )
    artifact = result.scalars().first()
    if artifact:
        artifact.title = title
        artifact.content = content
        artifact.meta = meta
        return

    db.add(
        Artifact(
            paper_id=paper_id,
            artifact_type=artifact_type,
            title=title,
            content=content,
            meta=meta,
        )
    )


async def _load_existing_artifacts(db: AsyncSession, paper_id: int) -> dict:
    result = await db.execute(select(Artifact).where(Artifact.paper_id == paper_id))
    existing: dict = {}
    for artifact in result.scalars().all():
        state_key = ARTIFACT_STATE_KEYS.get(artifact.artifact_type)
        if not state_key:
            continue
        if artifact.artifact_type == "presentation" and artifact.meta:
            existing[state_key] = artifact.meta
        else:
            existing[state_key] = artifact.content
    return existing


async def _load_recent_qa_history(db: AsyncSession, paper_id: int, limit: int = 5) -> list[dict[str, str]]:
    result = await db.execute(
        select(Artifact)
        .where(Artifact.paper_id == paper_id, Artifact.artifact_type == "qa")
        .order_by(Artifact.created_at.desc())
        .limit(limit)
    )
    artifacts = list(result.scalars().all())
    history: list[dict[str, str]] = []
    for artifact in reversed(artifacts):
        meta = artifact.meta or {}
        question = str(meta.get("question") or artifact.title.replace("问答:", "", 1).strip())
        history.append({"question": question, "answer": artifact.content or ""})
    return history


async def run_full_pipeline(
    db: AsyncSession,
    task: AgentTask,
    paper: Paper,
    goals: list[str],
) -> dict:
    task.status = TaskStatus.running
    await db.commit()

    try:
        existing_artifacts = await _load_existing_artifacts(db, paper.id)
        state: ResearchState = {
            "paper_id": paper.id,
            "paper_title": paper.title,
            "paper_text": paper.parsed_markdown or paper.abstract or "",
            "goals": goals,
            "task_id": task.id,
            "traces": [],
            **existing_artifacts,
        }
        logger = TraceLogger(db, task.id)
        await logger.log(
            "MainAgent",
            "pipeline_start",
            thought=" -> ".join(goals),
            tool_calls={"goals": goals, "paper_chars": len(state["paper_text"])},
            output_summary="Pipeline started.",
        )
        final = await asyncio.wait_for(run_pipeline(state), timeout=PIPELINE_TIMEOUT_SECONDS)

        if not await _paper_exists(db, paper.id) or not await _task_exists(db, task.id):
            await db.rollback()
            return {}

        await _persist_traces(db, task.id, final.get("traces") or [])

        if final.get("understanding"):
            await _upsert_artifact(
                db,
                paper.id,
                "understanding",
                "论文深度理解",
                final["understanding"],
            )
        if final.get("implementation_notes"):
            await _upsert_artifact(
                db,
                paper.id,
                "implementation",
                "实现要点与复现摘要",
                final["implementation_notes"],
            )
        if final.get("code_skeleton"):
            await _upsert_artifact(
                db,
                paper.id,
                "code",
                "代码原型骨架",
                final["code_skeleton"],
            )

        ppt_path = None
        if final.get("presentation"):
            pres = final["presentation"]
            content = pres.get("outline", "") + "\n\n" + pres.get("speech_script", "")
            await _upsert_artifact(
                db,
                paper.id,
                "presentation",
                "讲解与汇报材料",
                content,
                meta=pres,
            )
            ppt_path = export_pptx(paper.id, paper.title, pres)

        task.status = TaskStatus.completed
        task.result = {
            "understanding": final.get("understanding"),
            "implementation_notes": final.get("implementation_notes"),
            "code_skeleton": final.get("code_skeleton"),
            "presentation": final.get("presentation"),
            "pptx_path": ppt_path,
        }
        await db.commit()
        return task.result
    except asyncio.CancelledError:
        await db.rollback()
        raise
    except asyncio.TimeoutError:
        if await _task_exists(db, task.id):
            task.status = TaskStatus.failed
            task.error_message = f"Pipeline timed out after {PIPELINE_TIMEOUT_SECONDS} seconds"
            await db.commit()
        else:
            await db.rollback()
        raise
    except Exception as e:
        if await _task_exists(db, task.id):
            task.status = TaskStatus.failed
            task.error_message = str(e)
            await db.commit()
        else:
            await db.rollback()
        raise


async def run_qa_task(
    db: AsyncSession,
    task: AgentTask,
    paper: Paper,
    question: str,
) -> dict:
    task.status = TaskStatus.running
    await db.commit()
    logger = TraceLogger(db, task.id)

    try:
        from app.services.rag import get_paper_rag

        rag = get_paper_rag()
        if paper.parsed_markdown and not rag.has_current_index(paper.id, paper.parsed_markdown):
            rag.index_paper(paper.id, paper.parsed_markdown)

        await logger.log(
            "RAGAgent",
            "vector_retrieval",
            thought=question,
            tool_calls={"engine": "local_json", "embedding": "openai"},
        )

        history = await _load_recent_qa_history(db, paper.id)
        answer, hits = await rag.answer_with_rag(paper.id, question, paper.title, history=history)
        if not await _paper_exists(db, paper.id) or not await _task_exists(db, task.id):
            await db.rollback()
            return {}

        await logger.log(
            "AnalystAgent",
            "rag_answer",
            output_summary=answer[:500],
            tool_calls={"chunks_used": len(hits), "history_turns": len(history)},
        )

        db.add(
            Artifact(
                paper_id=paper.id,
                artifact_type="qa",
                title=f"问答: {question[:40]}",
                content=answer,
                meta={"question": question, "chunks": hits},
            )
        )
        task.status = TaskStatus.completed
        task.result = {"answer": answer, "sources": hits}
        await db.commit()
        return task.result
    except asyncio.CancelledError:
        await db.rollback()
        raise
    except Exception as e:
        if await _task_exists(db, task.id):
            task.status = TaskStatus.failed
            task.error_message = str(e)
            await db.commit()
        else:
            await db.rollback()
        raise


async def get_task_with_traces(db: AsyncSession, task_id: int) -> AgentTask | None:
    result = await db.execute(
        select(AgentTask)
        .where(AgentTask.id == task_id)
        .options(selectinload(AgentTask.traces))
    )
    return result.scalar_one_or_none()
