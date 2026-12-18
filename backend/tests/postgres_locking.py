import asyncio
from collections.abc import Coroutine
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def commit_while_blocked[Result](
    blocker: AsyncSession,
    writer_pid: int,
    operation: Coroutine[Any, Any, Result],
) -> Result:
    task = asyncio.create_task(operation)
    try:
        async with asyncio.timeout(5):
            while not await blocker.scalar(
                text("SELECT pg_backend_pid() = ANY(pg_blocking_pids(:pid))"),
                {"pid": writer_pid},
            ):
                assert not task.done(), (
                    "The write finished before the lock was released"
                )
                await asyncio.sleep(0.01)

        await blocker.commit()
        return await asyncio.wait_for(task, timeout=5)
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
