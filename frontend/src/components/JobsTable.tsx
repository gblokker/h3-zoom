import type { Job } from '../services/api';
import './JobsTable.css';

interface JobsTableProps {
  jobs: Job[];
  isLoading: boolean;
  error: string;
}

function Timestamp({ value }: { value: string | null }) {
  return value ? <time dateTime={value}>{new Date(value).toLocaleString()}</time> : '—';
}

export function JobsTable({ jobs, isLoading, error }: JobsTableProps) {
  return (
    <div className="table-container">
      <table aria-busy={isLoading}>
        <caption>Jobs, newest first</caption>
        <thead>
          <tr>
            <th scope="col">ID</th>
            <th scope="col">Input</th>
            <th scope="col">Status</th>
            <th scope="col">Score</th>
            <th scope="col">Created</th>
            <th scope="col">Finished</th>
          </tr>
        </thead>
        <tbody>
          {isLoading ? (
            <tr><td colSpan={6} role="status">Loading jobs…</td></tr>
          ) : jobs.length === 0 ? (
            <tr><td colSpan={6}>{error ? 'Jobs could not be loaded.' : 'No jobs yet.'}</td></tr>
          ) : (
            jobs.map((job) => (
              <tr key={job.unique_id}>
                <td className="job-id">{job.unique_id}</td>
                <td className="job-input">{job.original_data}</td>
                <td><span className={`status status-${job.status}`}>{job.status}</span></td>
                <td>{job.score ?? '—'}</td>
                <td><Timestamp value={job.created_at} /></td>
                <td><Timestamp value={job.finished_at} /></td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}
