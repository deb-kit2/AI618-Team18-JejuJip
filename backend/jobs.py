"""In-process async background job manager with progress tracking & latency metrics."""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, Awaitable, Callable

from backend.schemas import JobStatus


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, JobStatus] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def get(self, job_id: str) -> JobStatus | None:
        return self._jobs.get(job_id)

    def list_for_project(self, project_id: str) -> list[JobStatus]:
        return sorted(
            [j for j in self._jobs.values() if j.project_id == project_id],
            key=lambda j: j.created_at,
            reverse=True,
        )

    def submit(
        self,
        project_id: str,
        mode: str,
        kind: str,
        provider: str,
        coro_factory: Callable[[Callable[[float, str, str], None]], Awaitable[dict[str, Any]]],
    ) -> JobStatus:
        job_id = f"job_{uuid.uuid4().hex[:10]}"
        status = JobStatus(
            id=job_id,
            project_id=project_id,
            mode=mode,  # type: ignore[arg-type]
            kind=kind,  # type: ignore[arg-type]
            provider=provider,
            status="queued",
            progress=0.0,
            phase="Queued",
            sub="",
            created_at=time.time(),
        )
        self._jobs[job_id] = status

        def on_progress(p: float, phase: str, sub: str = "") -> None:
            status.progress = max(0.0, min(1.0, float(p)))
            status.phase = phase
            status.sub = sub

        async def _runner() -> None:
            status.status = "running"
            status.started_at = time.time()
            try:
                result = await coro_factory(on_progress)
                status.result = result
                status.progress = 1.0
                status.phase = "Done"
                status.status = "done"
            except asyncio.CancelledError:
                status.status = "cancelled"
                status.phase = "Cancelled"
                raise
            except Exception as exc:
                status.status = "failed"
                status.phase = "Failed"
                status.error = str(exc)
            finally:
                status.finished_at = time.time()

        self._tasks[job_id] = asyncio.create_task(_runner())
        return status

    def cancel(self, job_id: str) -> JobStatus | None:
        task = self._tasks.get(job_id)
        if task and not task.done():
            task.cancel()
        return self._jobs.get(job_id)


job_manager = JobManager()
