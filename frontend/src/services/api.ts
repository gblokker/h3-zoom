export interface Job {
  unique_id: string;
  original_data: string;
  score: number | null;
  status: 'pending' | 'failure' | 'processing' | 'done';
  created_at: string;
  finished_at: string | null;
}

export const JOBS_PER_PAGE = 10;

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, options);

  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    let message = `API request failed (${response.status}).`;

    if (body && typeof body === 'object' && 'detail' in body) {
      const detail = body.detail;
      if (typeof detail === 'string') {
        message = detail;
      } else if (detail && typeof detail === 'object') {
        if ('message' in detail && typeof detail.message === 'string') {
          message = detail.message;
        }
        if ('unique_id' in detail && typeof detail.unique_id === 'string') {
          message += ` Job ID: ${detail.unique_id}.`;
        }
      }
    }

    throw new Error(message);
  }

  return response.json() as Promise<T>;
}

export async function getJobs(page: number, signal?: AbortSignal) {
  // Fetch one extra job to detect the next page without a separate count request.
  const params = new URLSearchParams({
    limit: String(JOBS_PER_PAGE + 1),
    offset: String(page * JOBS_PER_PAGE),
  });
  const { jobs } = await request<{ jobs: Job[] }>(`/jobs/all?${params}`, { signal });

  return {
    jobs: jobs.slice(0, JOBS_PER_PAGE),
    hasNextPage: jobs.length > JOBS_PER_PAGE,
  };
}

export function createJob(originalData: string): Promise<Job> {
  return request<Job>('/jobs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ original_data: originalData }),
  });
}
