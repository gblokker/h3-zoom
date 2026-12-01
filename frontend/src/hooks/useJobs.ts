import { useCallback, useEffect, useRef, useState } from 'react';
import { getJobs, type Job } from '../services/api';

export function useJobs() {
  const [data, setData] = useState({
    jobs: [] as Job[],
    page: 0,
    hasNextPage: false,
  });
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const activeRequest = useRef<AbortController | null>(null);

  const loadPage = useCallback(async (page: number) => {
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setIsLoading(true);
    setError('');

    try {
      const result = await getJobs(page, controller.signal);
      if (!controller.signal.aborted) {
        setData({ ...result, page });
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        setError(error instanceof Error ? error.message : 'Could not load jobs.');
      }
    } finally {
      if (!controller.signal.aborted) {
        setIsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadPage(0);
    // Future option: poll by calling loadPage on an interval, with cleanup.
    // For now, jobs refresh only on load, page changes, creation, or button clicks.
    return () => activeRequest.current?.abort();
  }, [loadPage]);

  return { ...data, isLoading, error, loadPage, refresh: () => loadPage(data.page) };
}
