"""将智能体步骤写入数据库，供前端展示。"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import AgentTrace


class TraceLogger:
    def __init__(self, db: AsyncSession, task_id: int):
        self.db = db
        self.task_id = task_id
        self._step = 0

    async def log(
        self,
        agent_name: str,
        action: str,
        *,
        thought: str | None = None,
        tool_calls: dict | None = None,
        output_summary: str | None = None,
    ) -> None:
        self._step += 1
        trace = AgentTrace(
            task_id=self.task_id,
            agent_name=agent_name,
            step=self._step,
            action=action,
            thought=thought,
            tool_calls=tool_calls,
            output_summary=output_summary,
        )
        self.db.add(trace)
        await self.db.commit()

    async def list_traces(self) -> list[AgentTrace]:
        result = await self.db.execute(
            select(AgentTrace)
            .where(AgentTrace.task_id == self.task_id)
            .order_by(AgentTrace.step)
        )
        return list(result.scalars().all())
