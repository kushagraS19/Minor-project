import { useEffect, useState } from 'react';
import {
  createProject,
  updateProject,
  uploadProjectScheduleFile,
} from '../../services/apiClient';
import { SiteLocationMapPicker } from '../location/SiteLocationMapPicker';
import { Button } from '../ui/Button';
import { SelectInput, TextArea, TextInput } from '../ui/Input';
import { Modal } from '../ui/Modal';
import './ProjectsWorkspace.css';

export const PROJECT_STATUS_OPTIONS = [
  { value: 'planned', label: 'Planned' },
  { value: 'active', label: 'Active' },
  { value: 'in_progress', label: 'In Progress' },
  { value: 'at_risk', label: 'At Risk' },
  { value: 'delayed', label: 'Delayed' },
  { value: 'completed', label: 'Completed' },
];

const EMPTY_FORM = {
  name: '',
  status: 'planned',
  location: '',
  description: '',
  planned_start_date: '2026-01-15',
  planned_end_date: '2026-12-15',
  site_latitude: 28.6139,
  site_longitude: 77.2090,
  geofence_radius_meters: '100',
};

function buildInitialForm(project) {
  if (!project) return { ...EMPTY_FORM };
  return {
    name: project.name || '',
    status: project.status || 'planned',
    location: project.location || '',
    description: project.description || '',
    planned_start_date: project.planned_start_date || '2026-01-15',
    planned_end_date: project.planned_end_date || '2026-12-15',
    site_latitude:
      project.site_latitude !== null && project.site_latitude !== undefined
        ? project.site_latitude
        : 28.6139,
    site_longitude:
      project.site_longitude !== null && project.site_longitude !== undefined
        ? project.site_longitude
        : 77.2090,
    geofence_radius_meters: String(project.geofence_radius_meters ?? 100),
  };
}

export function ProjectFormModal({ open, onClose, project = null, onSaved }) {
  const isEditing = Boolean(project);
  const [form, setForm] = useState(() => buildInitialForm(project));
  const [scheduleFile, setScheduleFile] = useState(null);
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) {
      setForm(buildInitialForm(project));
      setScheduleFile(null);
      setFormError('');
    }
  }, [open, project]);

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError('');

    const trimmedName = form.name.trim();
    const radius = Number(form.geofence_radius_meters);
    if (!trimmedName) {
      setFormError('Project name is required.');
      return;
    }
    if (!Number.isFinite(radius) || radius <= 0) {
      setFormError('Geofence radius must be a positive number of metres.');
      return;
    }
    if (
      !Number.isFinite(form.site_latitude) ||
      !Number.isFinite(form.site_longitude) ||
      form.site_latitude < -90 ||
      form.site_latitude > 90 ||
      form.site_longitude < -180 ||
      form.site_longitude > 180
    ) {
      setFormError('Select a valid construction site location on the map.');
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

    setSaving(true);
    try {
      let saved;
      if (isEditing) {
        saved = await updateProject(project.id, {
          name: trimmedName,
          status: form.status,
          location: form.location.trim() || null,
          description: form.description.trim() || null,
          planned_start_date: form.planned_start_date,
          planned_end_date: form.planned_end_date,
          site_latitude: form.site_latitude,
          site_longitude: form.site_longitude,
          geofence_radius_meters: radius,
        });
      } else {
        saved = await createProject({
          name: trimmedName,
          location: form.location.trim() || null,
          description: form.description.trim() || null,
          planned_start_date: form.planned_start_date,
          planned_end_date: form.planned_end_date,
          site_latitude: form.site_latitude,
          site_longitude: form.site_longitude,
          geofence_radius_meters: radius,
        });
      }

      let scheduleUploadError = '';
      let uploadedSchedule = null;
      if (!isEditing && scheduleFile) {
        try {
          uploadedSchedule = await uploadProjectScheduleFile(saved.id, scheduleFile);
        } catch (uploadErr) {
          scheduleUploadError = uploadErr.message || 'Schedule upload failed.';
        }
      }

      onClose();
      if (onSaved) {
        await onSaved(saved, isEditing, { uploadedSchedule, scheduleUploadError });
      }
    } catch (error) {
      setFormError(error.message || 'Unable to save project.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={isEditing ? 'Edit Project & Site Geofence' : 'New Project & Site Geofence'}
      subtitle="Configure project timeline, construction site address, exact map pin, and geofence radius."
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="project-site-form"
            variant="primary"
            size="sm"
            disabled={saving}
          >
            {saving ? 'Saving...' : isEditing ? 'Save Changes' : 'Create Project'}
          </Button>
        </>
      }
    >
      <form id="project-site-form" className="project-site-form" onSubmit={handleSubmit}>
        <TextInput
          label="Project Name"
          placeholder="e.g. Northgate Commercial Tower"
          value={form.name}
          onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
          required
        />

        {isEditing && (
          <SelectInput
            label="Project Status"
            value={form.status}
            onChange={(event) => setForm((prev) => ({ ...prev, status: event.target.value }))}
          >
            {PROJECT_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </SelectInput>
        )}

        <TextInput
          label="Construction Site Address"
          placeholder="Plot 14, Sector 62, Noida"
          value={form.location}
          onChange={(event) => setForm((prev) => ({ ...prev, location: event.target.value }))}
        />

        <div className="project-site-form__row">
          <TextInput
            label="Planned Start Date"
            type="date"
            value={form.planned_start_date}
            onChange={(event) =>
              setForm((prev) => ({ ...prev, planned_start_date: event.target.value }))
            }
            required
          />
          <TextInput
            label="Planned End Date"
            type="date"
            value={form.planned_end_date}
            onChange={(event) =>
              setForm((prev) => ({ ...prev, planned_end_date: event.target.value }))
            }
            required
          />
        </div>

        <TextInput
          label="Geofence Radius (metres)"
          type="number"
          min="10"
          max="5000"
          step="5"
          hint="Default is 100 metres. Evidence submitted outside this radius is rejected."
          value={form.geofence_radius_meters}
          onChange={(event) =>
            setForm((prev) => ({
              ...prev,
              geofence_radius_meters: event.target.value,
            }))
          }
          required
        />

        <SiteLocationMapPicker
          latitude={form.site_latitude}
          longitude={form.site_longitude}
          radiusMeters={form.geofence_radius_meters}
          onChangeCoordinates={(lat, lon) =>
            setForm((prev) => ({
              ...prev,
              site_latitude: lat,
              site_longitude: lon,
            }))
          }
        />

        <TextArea
          label="Project Scope Notes"
          rows={2}
          placeholder="Optional structural scope summary..."
          value={form.description}
          onChange={(event) =>
            setForm((prev) => ({ ...prev, description: event.target.value }))
          }
        />

        {!isEditing && (
          <div className="ui-field">
            <label htmlFor="create-project-schedule-file" className="ui-field__label">
              Upload Initial Schedule (PDF, .xlsx, .csv — optional)
            </label>
            <input
              id="create-project-schedule-file"
              type="file"
              accept=".pdf,.xlsx,.csv,application/pdf,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              className="ui-input"
              onChange={(event) => setScheduleFile(event.target.files?.[0] || null)}
            />
            <span className="ui-field__hint">
              Uploaded schedules extract into an editable preview for manager approval before saving as baseline.
            </span>
          </div>
        )}

        {formError && (
          <div className="projects-banner projects-banner--error" role="alert">
            {formError}
          </div>
        )}
      </form>
    </Modal>
  );
}
