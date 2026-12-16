import { useEffect, useState } from 'react';
import { reviewAiProgressRecord } from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { SelectInput, TextArea, TextInput } from '../ui/Input';
import { Modal } from '../ui/Modal';

export function ReviewAiProgressModal({
  open,
  onClose,
  projectId,
  activity,
  aiRecord,
  onReviewed,
  onInspectEvidence,
}) {
  const [decision, setDecision] = useState('approved');
  const [progressPct, setProgressPct] = useState('0');
  const [remainingWork, setRemainingWork] = useState('');
  const [notes, setNotes] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open && aiRecord) {
      setDecision('approved');
      setProgressPct(String(aiRecord.approved_progress_percentage ?? aiRecord.progress_percentage ?? 0));
      setRemainingWork(aiRecord.remaining_work_estimate || '');
      setNotes('');
      setError('');
    }
  }, [open, aiRecord]);

  async function handleSubmit(event) {
    event.preventDefault();
    if (!aiRecord || !activity) return;
    setError('');

    let numeric = null;
    if (decision !== 'rejected') {
      numeric = Number(progressPct);
      if (!Number.isFinite(numeric) || numeric < 0 || numeric > 100) {
        setError('Approved progress must be between 0 and 100.');
        return;
      }
    }

    setSubmitting(true);
    try {
      const result = await reviewAiProgressRecord(projectId, activity.id, aiRecord.id, {
        decision,
        progress_percentage: decision === 'rejected' ? null : numeric,
        remaining_work_estimate: remainingWork.trim() || null,
        notes: notes.trim() || null,
      });
      onClose();
      if (onReviewed) {
        await onReviewed(result);
      }
    } catch (err) {
      setError(err.message || 'Unable to save progress review.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={`Review AI Estimate · ${activity?.name || ''}`}
      subtitle="Only approved or corrected progress updates official activity completion and delay calculations."
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          {aiRecord?.evidence_id && onInspectEvidence && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => onInspectEvidence(aiRecord.evidence_id)}
            >
              Inspect Evidence #{aiRecord.evidence_id}
            </Button>
          )}
          <Button
            type="submit"
            form="review-ai-progress-form"
            variant="primary"
            size="sm"
            disabled={submitting}
          >
            {submitting ? 'Saving...' : 'Save Review'}
          </Button>
        </>
      }
    >
      {aiRecord && (
        <form id="review-ai-progress-form" className="progress-modal-form" onSubmit={handleSubmit}>
          <div className="progress-kv progress-kv--ai">
            <span className="progress-kv__label">AI Estimated Progress</span>
            <strong className="progress-kv__val mono">
              {Number(aiRecord.progress_percentage).toFixed(1)}%
            </strong>
            <span className="progress-kv__meta">
              Status:{' '}
              <Badge
                tone={
                  aiRecord.approval_status === 'approved' || aiRecord.approval_status === 'corrected'
                    ? 'on_track'
                    : aiRecord.approval_status === 'rejected'
                      ? 'delayed'
                      : 'at_risk'
                }
              >
                {String(aiRecord.approval_status || 'pending_approval').replace(/_/g, ' ')}
              </Badge>
            </span>
          </div>

          <SelectInput
            label="Manager Decision"
            value={decision}
            onChange={(event) => {
              const next = event.target.value;
              setDecision(next);
              if (next === 'approved') {
                setProgressPct(String(aiRecord.progress_percentage));
              }
            }}
          >
            <option value="approved">Approve AI Estimate ({aiRecord.progress_percentage}%)</option>
            <option value="corrected">Correct Progress Percentage</option>
            <option value="rejected">Reject AI Estimate</option>
          </SelectInput>

          {decision !== 'rejected' && (
            <TextInput
              label={
                decision === 'corrected' ? 'Corrected Progress (%)' : 'Approved Progress (%)'
              }
              type="number"
              min="0"
              max="100"
              step="0.5"
              value={progressPct}
              onChange={(event) => {
                setProgressPct(event.target.value);
                if (
                  decision === 'approved' &&
                  Number(event.target.value) !== Number(aiRecord.progress_percentage)
                ) {
                  setDecision('corrected');
                }
              }}
              required
            />
          )}

          {decision !== 'rejected' && (
            <TextInput
              label="Remaining Work Estimate (Optional)"
              maxLength={500}
              value={remainingWork}
              onChange={(event) => setRemainingWork(event.target.value)}
            />
          )}

          <TextArea
            label="Review Notes (Optional)"
            rows={3}
            maxLength={1000}
            placeholder="Verification comments or reason for correction/rejection..."
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
          />

          {error && (
            <div className="progress-alert progress-alert--error" role="alert">
              {error}
            </div>
          )}
        </form>
      )}
    </Modal>
  );
}
