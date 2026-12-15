import { useEffect, useState } from 'react';
import { confirmActivityProgress } from '../../services/apiClient';
import { Button } from '../ui/Button';
import { SelectInput, TextArea, TextInput } from '../ui/Input';
import { Modal } from '../ui/Modal';

export function ConfirmProgressModal({
  open,
  onClose,
  projectId,
  activity,
  activityEvidences = [],
  currentAuthoritative,
  onConfirmed,
}) {
  const [progressPct, setProgressPct] = useState('0');
  const [remainingWork, setRemainingWork] = useState('');
  const [evidenceId, setEvidenceId] = useState('');
  const [notes, setNotes] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open && activity) {
      const initialPct =
        currentAuthoritative?.progress_percentage ?? activity.progress ?? 0;
      setProgressPct(String(initialPct));
      setRemainingWork(currentAuthoritative?.remaining_work_estimate || '');
      setEvidenceId('');
      setNotes('');
      setError('');
    }
  }, [open, activity, currentAuthoritative]);

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');
    const numeric = Number(progressPct);
    if (!Number.isFinite(numeric) || numeric < 0 || numeric > 100) {
      setError('Confirmed progress must be between 0 and 100.');
      return;
    }

    setSubmitting(true);
    try {
      const saved = await confirmActivityProgress(projectId, activity.id, {
        progress_percentage: numeric,
        remaining_work_estimate: remainingWork.trim() || null,
        evidence_id: evidenceId ? Number(evidenceId) : null,
        notes: notes.trim() || null,
      });
      onClose();
      if (onConfirmed) {
        await onConfirmed(saved);
      }
    } catch (err) {
      setError(err.message || 'Unable to confirm activity progress.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={`Confirm Progress · ${activity?.name || ''}`}
      subtitle="Manager confirmation becomes the authoritative activity progress without overwriting AI history."
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="confirm-progress-form"
            variant="primary"
            size="sm"
            disabled={submitting}
          >
            {submitting ? 'Saving...' : 'Confirm Progress'}
          </Button>
        </>
      }
    >
      <form id="confirm-progress-form" className="progress-modal-form" onSubmit={handleSubmit}>
        <TextInput
          label="Confirmed Progress (%)"
          type="number"
          min="0"
          max="100"
          step="0.5"
          value={progressPct}
          onChange={(event) => setProgressPct(event.target.value)}
          required
        />

        <TextInput
          label="Remaining Work Estimate (Optional)"
          placeholder="e.g. Curing and final column plastering left"
          maxLength={500}
          value={remainingWork}
          onChange={(event) => setRemainingWork(event.target.value)}
        />

        <SelectInput
          label="Supporting Evidence (Optional)"
          value={evidenceId}
          onChange={(event) => setEvidenceId(event.target.value)}
        >
          <option value="">No specific evidence linked</option>
          {activityEvidences.map((ev) => (
            <option key={ev.id} value={ev.id}>
              #{ev.id} · {ev.original_filename} (
              {new Date(ev.uploaded_at || ev.captured_at).toLocaleDateString()})
            </option>
          ))}
        </SelectInput>

        <TextArea
          label="Verification Notes (Optional)"
          rows={3}
          maxLength={1000}
          placeholder="Site inspection sign-off comments..."
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
        />

        {error && (
          <div className="progress-alert progress-alert--error" role="alert">
            {error}
          </div>
        )}
      </form>
    </Modal>
  );
}
