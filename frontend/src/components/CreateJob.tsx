import { useId, useRef, useState, type SubmitEvent } from 'react';
import { createJob, type Job } from '../services/api';
import './CreateJob.css';

interface CreateJobProps {
  disabled?: boolean;
  onCreated: (job: Job) => void;
}

export function CreateJob({ disabled = false, onCreated }: CreateJobProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const headingId = useId();
  const inputId = useId();
  const [originalData, setOriginalData] = useState('');
  const [isCreating, setIsCreating] = useState(false);
  const [error, setError] = useState('');

  function openDialog() {
    setOriginalData('');
    setError('');
    dialog.current?.showModal();
  }

  async function handleCreate(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled || isCreating || !originalData.trim()) return;

    setIsCreating(true);
    setError('');
    let job: Job;
    try {
      job = await createJob(originalData);
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Could not create job.';
      setError(`${message} Refresh before submitting again; the job may already have been saved.`);
      return;
    } finally {
      setIsCreating(false);
    }

    setOriginalData('');
    dialog.current?.close();
    onCreated(job);
  }

  return (
    <>
      <button type="button" disabled={disabled || isCreating} onClick={openDialog}>
        Create job
      </button>
      <dialog
        ref={dialog}
        className="create-job-dialog"
        aria-labelledby={headingId}
        onCancel={(event) => { if (isCreating) event.preventDefault(); }}
      >
        <h2 id={headingId}>Create a job</h2>
        <form onSubmit={handleCreate}>
          <label htmlFor={inputId}>Job input</label>
          <textarea
            id={inputId}
            name="original_data"
            value={originalData}
            onChange={(event) => setOriginalData(event.target.value)}
            rows={3}
            required
            autoFocus
            disabled={isCreating}
          />
          <div className="dialog-actions">
            <button type="button" onClick={() => dialog.current?.close()} disabled={isCreating}>
              Cancel
            </button>
            <button type="submit" disabled={disabled || isCreating || !originalData.trim()}>
              {isCreating ? 'Creating…' : 'Create job'}
            </button>
          </div>
        </form>
        {error && <p className="creation-error" role="alert">{error}</p>}
      </dialog>
    </>
  );
}
