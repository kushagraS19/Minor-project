import { useEffect, useState } from 'react';
import { createProjectMilestone, updateProjectMilestone } from '../../services/apiClient';
import { Button } from '../ui/Button';
import { SelectInput, TextArea, TextInput } from '../ui/Input';
import { Modal } from '../ui/Modal';

export const MILESTONE_STATUS_OPTIONS = [
  { value: 'pending', label: 'Pending' },
  { value: 'upcoming', label: 'Upcoming' },
  { value: 'at_risk', label: 'At Risk' },
  { value: 'delayed', label: 'Delayed' },
  { value: 'completed', label: 'Completed' },
];

function buildInitialForm(milestone, project) {
  if (milestone) {
    return {
      name: milestone.name || '',
      description: milestone.description || '',
      planned_date: milestone.planned_date || '',
      actual_date: milestone.actual_date || '',
      status: milestone.status || 'pending',
    };
  }
  return {
    name: '',
    description: '',
    planned_date: project?.planned_end_date || '2026-03-15',
    actual_date: '',
    status: 'pending',
  };
}

export function MilestoneFormModal({
  open,
  onClose,
  project,
  milestone = null,
  onSaved,
}) {
  const isEditing = Boolean(milestone);
  const [form, setForm] = useState(() => buildInitialForm(milestone, project));
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) {
      setForm(buildInitialForm(milestone, project));
      setFormError('');
    }
  }, [open, milestone, project]);

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError('');

    const trimmedName = form.name.trim();
    if (!trimmedName) {
      setFormError('Milestone name is required.');
      return;
    }
    if (!form.planned_date) {
      setFormError('Due date is required.');
      return;
    }

    const payload = {
      name: trimmedName,
      description: form.description.trim() || null,
      planned_date: form.planned_date,
      actual_date: form.actual_date || null,
      status: form.status,
    };

    setSaving(true);
    try {
      const saved = isEditing
        ? await updateProjectMilestone(project.id, milestone.id, payload)
        : await createProjectMilestone(project.id, payload);
      onClose();
      if (onSaved) {
        await onSaved(saved, isEditing);
      }
    } catch (error) {
      setFormError(error.message || 'Unable to save milestone.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={isEditing ? 'Edit Project Milestone' : 'New Project Milestone'}
      subtitle="Track target due dates and milestone completion status."
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="milestone-schedule-form"
            variant="primary"
            size="sm"
            disabled={saving}
          >
            {saving ? 'Saving...' : isEditing ? 'Save Milestone' : 'Create Milestone'}
          </Button>
        </>
      }
    >
      <form id="milestone-schedule-form" className="schedule-modal-form" onSubmit={handleSubmit}>
        <TextInput
          label="Milestone Name"
          placeholder="e.g. Ground Floor Plinth Sign-Off"
          value={form.name}
          onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
          required
        />

        <div className="schedule-modal-form__row">
          <TextInput
            label="Due Date"
            type="date"
            value={form.planned_date}
            onChange={(event) =>
              setForm((prev) => ({ ...prev, planned_date: event.target.value }))
            }
            required
          />
          <TextInput
            label="Actual Date (Optional)"
            type="date"
            value={form.actual_date}
            onChange={(event) =>
              setForm((prev) => ({ ...prev, actual_date: event.target.value }))
            }
          />
        </div>

        <SelectInput
          label="Status"
          value={form.status}
          onChange={(event) => setForm((prev) => ({ ...prev, status: event.target.value }))}
        >
          {MILESTONE_STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </SelectInput>

        <TextArea
          label="Notes"
          rows={2}
          placeholder="Acceptance criteria or inspection dependency..."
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
