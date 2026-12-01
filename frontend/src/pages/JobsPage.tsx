import { useState } from 'react';
import { CreateJob } from '../components/CreateJob';
import { JobsTable } from '../components/JobsTable';
import { useJobs } from '../hooks/useJobs';
import './JobsPage.css';

export function JobsPage() {
  const { jobs, page, hasNextPage, isLoading, error, loadPage, refresh } = useJobs();
  const [notice, setNotice] = useState('');

  return (
    <main>
      <header>
        <p className="app-name">H3 Zoom</p>
        <h1>Jobs</h1>
        <p>Create a job, then refresh to check its status.</p>
      </header>

      <section aria-labelledby="jobs-heading">
        <div className="toolbar">
          <h2 id="jobs-heading">All jobs</h2>
          <div className="toolbar-actions">
            <CreateJob disabled={isLoading} onCreated={(job) => {
              setNotice(`Created job ${job.unique_id}.`);
              void refresh();
            }} />
            <button type="button" onClick={() => void refresh()} disabled={isLoading}>
              {isLoading ? 'Refreshing…' : 'Refresh'}
            </button>
          </div>
        </div>
        <p className="notice" role="status">{notice}</p>
        {error && <p className="error" role="alert">{error} Try refreshing again.</p>}
        <JobsTable jobs={jobs} isLoading={isLoading} error={error} />
        <nav className="pagination" aria-label="Job pages">
          <button type="button" onClick={() => void loadPage(page - 1)} disabled={isLoading || page === 0}>
            Previous
          </button>
          <span role="status">Page {page + 1}</span>
          <button type="button" onClick={() => void loadPage(page + 1)} disabled={isLoading || !hasNextPage}>
            Next
          </button>
        </nav>
      </section>
    </main>
  );
}
