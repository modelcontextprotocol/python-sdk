from typing import Literal

import anyio

from mcp import Method
from mcp.client import ClaimContext, ClientExtension, ResultClaim
from mcp.types import CallToolResult, RequestParams, Result


class JobStarted(Result):
    result_type: Literal["com.example/job"] = "com.example/job"
    job_id: str
    poll_seconds: float


class JobParams(RequestParams):
    job_id: str


class JobStatus(Result):
    result: CallToolResult | None = None


GET_JOB = Method("com.example/jobs/get", JobParams, JobStatus)


class Jobs(ClientExtension):
    identifier = "com.example/jobs"

    async def wait(self, job: JobStarted, ctx: ClaimContext) -> CallToolResult:
        params = JobParams(job_id=job.job_id)
        while True:
            await anyio.sleep(job.poll_seconds)
            status = await ctx.session.request(GET_JOB, params, read_timeout_seconds=ctx.read_timeout_seconds)
            if status.result is not None:
                return status.result

    # Overrides ClientExtension.claims().
    def claims(self) -> list[ResultClaim[JobStarted]]:
        return [ResultClaim(result_type="com.example/job", model=JobStarted, resolve=self.wait)]
