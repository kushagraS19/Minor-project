import { useEffect, useState } from 'react';
import { createProjectActivity, updateProjectActivity } from '../../services/apiClient';
import { Button } from '../ui/Button';
import { SelectInput, TextArea, TextInput } from '../ui/Input';
import { Modal } from '../ui/Modal';

export const ACTIVITY_STATUS_OPTIONS = [
  { value: 'not_started', label: 'Not Started' },
  { value: 'in_progress', label: 'In Progress' },
  { value: 'on_track', label: 'On Track' },
  { value: 'at_risk', label: 'At Risk' },
  { value: 'delayed', label: 'Delayed' },
  { value: 'completed', label: 'Completed' },
];

function computeDurationDays(startStr, endStr) {
  if (!startStr || !endStr) return '';
  const start = Date.parse(`${startStr}T00:00:00Z`);
  const end = Date.parse(`${endStr}T00:00:00Z`);
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return '';
  return String(Math.floor((end - start) / 86400000) + 1);
}

function addDaysToIso(startStr, daysToAdd) {
  if (!startStr || !Number.isFinite(daysToAdd) || daysToAdd < 1) return '';
  const start = Date.parse(`${startStr}T00:00:00Z`);
  if (!Number.isFinite(start)) return '';
  const target = new Date(start + (daysToAdd - 1) * 86400000);
  return target.toISOString().slice(0, 10);
}

function buildInitialForm(activity, project) {
  if (activity) {
    return {
      name: activity.name || '',
      description: activity.description || '',
      planned_start_date: activity.planned_start_date || '',
      planned_end_date: activity.planned_end_date || '',
      duration_days:
        activity.duration_days !== undefined && activity.duration_days !== null
          ? String(activity.duration_days)
          : computeDurationDays(activity.planned_start_date, activity.planned_end_date),
      progress: String(activity.progress ?? 0),
      status: activity.status || 'not_started',
    };
  }
  const defaultStart = project?.planned_start_date || '2026-02-01';
  const defaultEnd = project?.planned_end_date || '2026-03-01';
  return {
    name: '',
    description: '',
    planned_start_date: defaultStart,
    planned_end_date: defaultEnd,
    duration_days: computeDurationDays(defaultStart, defaultEnd) || '29',
    progress: '0',
    status: 'not_started',
  };
}

export function ActivityFormModal({
  open,
  onClose,
  project,
  activity = null,
  onSaved,
}) {
  const isEditing = Boolean(activity);
  const [form, setForm] = useState(() => buildInitialForm(activity, project));
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) {
      setForm(buildInitialForm(activity, project));
      setFormError('');
    }
  }, [open, activity, project]);

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError('');

    const trimmedName = form.name.trim();
    const numericProgress = Number(form.progress);

    if (!trimmedName) {
      setFormError('Activity name is required.');
      return;
    }
    if (!form.planned_start_date || !form.planned_end_date) {
      setFormError('Both planned start and end dates are required.');
      return;
    }
    if (form.planned_end_date < form.planned_start_date) {
      setFormError('Planned end date cannot be earlier than planned start date.');
      return;
    }
    if (!Number.isFinite(numericProgress) || numericProgress < 0 || numericProgress > 100) {
      setFormError('Progress must be between 0 and 100.');
      return;
    }

    const payload = {
      name: trimmedName,
      description: form.description.trim() || null,
      planned_start_date: form.planned_start_date,
      planned_end_date: form.planned_end_date,
      progress: numericProgress,
      status: form.status,
    };

    setSaving(true);
    try {
      const saved = isEditing
        ? await updateProjectActivity(project.id, activity.id, payload)
        : await createProjectActivity(project.id, payload);
      onClose();
      if (onSaved) {
        await onSaved(saved, isEditing);
      }
    } catch (error) {
      setFormError(error.message || 'Unable to save activity.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={isEditing ? 'Edit Schedule Activity' : 'New Schedule Activity'}
      subtitle="Set activity timeline, planned progress target, and execution status."
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="activity-schedule-form"
            variant="primary"
            size="sm"
            disabled={saving}
          >
            {saving ? 'Saving...' : isEditing ? 'Save Activity' : 'Create Activity'}
          </Button>
        </>
      }
    >
      <form id="activity-schedule-form" className="schedule-modal-form" onSubmit={handleSubmit}>
        <TextInput
          label="Activity Name"
          placeholder="e.g. First Floor Slab Shuttering"
          value={form.name}
          onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
          required
        />

        <div className="schedule-modal-form__row">
          <TextInput
            label="Planned Start Date"
            type="date"
            value={form.planned_start_date}
            onChange={(event) => {
              const nextStart = event.target.value;
              setForm((prev) => ({
                ...prev,
                planned_start_date: nextStart,
                duration_days:
                  computeDurationDays(nextStart, prev.planned_end_date) || prev.duration_days,
              }));
            }}
            required
          />
          <TextInput
            label="Planned End Date"
            type="date"
            value={form.planned_end_date}
            onChange={(event) => {
              const nextEnd = event.target.value;
              setForm((prev) => ({
                ...prev,
                planned_end_date: nextEnd,
                duration_days:
                  computeDurationDays(prev.planned_start_date, nextEnd) || prev.duration_days,
              }));
            }}
            required
          />
        </div>

        <div className="schedule-modal-form__row">
          <TextInput
            label="Duration (days)"
            type="number"
            min="1"
            step="1"
            value={form.duration_days}
            onChange={(event) => {
              const raw = event.target.value;
              const num = Number(raw);
              setForm((prev) => ({
                ...prev,
                duration_days: raw,
                planned_end_date:
                  Number.isInteger(num) && num >= 1 && prev.planned_start_date
                    ? addDaysToIso(prev.planned_start_date, num) || prev.planned_end_date
                    : prev.planned_end_date,
              }));
            }}
            required
          />
          <TextInput
            label="Progress (%)"
            type="number"
            min="0"
            max="100"
            step="1"
            value={form.progress}
            onChange={(event) =>
              setForm((prev) => ({ ...prev, progress: event.target.value }))
            }
            required
          />
        </div>

        <SelectInput
          label="Status"
          value={form.status}
          onChange={(event) =>
            setForm((prev) => ({ ...prev, status: event.target.value }))
          }
        >
          {ACTIVITY_STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </SelectInput>

        <TextArea
          label="Description"
          rows={3}
          placeholder="Scope of work, structural zone, or inspection checklist notes..."
          value={form.description}
          onChange={(event) =>
            setForm((prev) => ({ ...prev, description: event.target.value }))
          }
        />

        {formError && (
          <div className="projects-banner projects-banner--error" role="alert">
            {formError}
          </div>
        )}
      </form>
    </Modal>
  );
}
