export interface TryOnJob {
  id: string;
  kind: string;
  status: "running" | "done" | "error" | "lost";
  result: any;
  error: string;
  elapsed: number;
}

export const LOST_JOB_ERROR = "后端中途重启了（通常是代码文件被修改触发的自动重载），这次生成中断了，请重试";

/** Poll a background try-on job until it finishes. Calls onTick with elapsed seconds. */
export async function waitForJob(
  jobId: string,
  onTick?: (elapsed: number) => void,
  intervalMs = 2000,
  maxMs = 6 * 60 * 1000
): Promise<TryOnJob> {
  const started = Date.now();
  while (Date.now() - started < maxMs) {
    await new Promise((r) => setTimeout(r, intervalMs));
    const resp = await fetch(`/api/tryon/jobs/${jobId}`);
    if (resp.status === 404) {
      // jobs live in backend memory: a backend restart (e.g. uvicorn --reload after a file edit) forgets them,
      // even though the work may have finished and been saved. Callers check the saved state themselves.
      return { id: jobId, kind: "", status: "lost", result: null, error: LOST_JOB_ERROR, elapsed: 0 };
    }
    if (!resp.ok) continue; // backend briefly down while restarting: keep polling
    const job: TryOnJob = await resp.json();
    onTick?.(job.elapsed);
    if (job.status !== "running") return job;
  }
  return { id: jobId, kind: "", status: "error", result: null, error: "等待超时，请稍后刷新查看", elapsed: 0 };
}

export async function readError(resp: Response): Promise<string> {
  try {
    const data = await resp.json();
    return data.detail || data.message || `请求失败（${resp.status}）`;
  } catch {
    return `请求失败（${resp.status}）`;
  }
}
