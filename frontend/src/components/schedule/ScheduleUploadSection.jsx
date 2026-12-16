import { useCallback, useEffect, useState } from 'react';
import {
  approveScheduleUpload,
  compareScheduleVersions,
  fetchProjectScheduleUploads,
  rejectScheduleUpload,
  updateScheduleUploadDraft,
  uploadProjectScheduleFile,
} from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { PlusIcon } from '../ui/Icons';
import { SelectInput, TextInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import './ScheduleUploadSection.css';

const ALLOWED_EXTS = ['.pdf', '.xlsx', '.csv'];
const MAX_BYTES = 10 * 1024 * 1024;

function computeDurationDays(startStr, endStr) {
  if (!startStr || !endStr) return '';
  const s = Date.parse(`${startStr}T00:00:00Z`);
  const e = Date.parse(`${endStr}T00:00:00Z`);
  if (!Number.isFinite(s) || !Number.isFinite(e) || e < s) return '';
  return String(Math.floor((e - s) / 86400000) + 1);
}

function addDaysToIso(startStr, days) {
  if (!startStr || !Number.isFinite(days) || days < 1) return '';
  const s = Date.parse(`${startStr}T00:00:00Z`);
  if (!Number.isFinite(s)) return '';
  return new Date(s + (days - 1) * 86400000).toISOString().slice(0, 10);
}

function uploadStatusTone(upload) {
  const status = typeof upload === 'string' ? upload : upload?.status;
  if (status === 'approved') {
    return typeof upload === 'object' && !upload.is_current_baseline ? 'neutral' : 'on_track';
  }
  if (status === 'extracted') return 'at_risk';
  if (status === 'rejected' || status === 'failed') return 'delayed';
  return 'neutral';
}

function uploadStatusLabel(upload) {
  const status = typeof upload === 'string' ? upload : upload?.status;
  if (status === 'approved') {
    if (typeof upload === 'object' && upload !== null) {
      return upload.is_current_baseline ? 'Current Baseline' : 'Superseded Baseline';
    }
    return 'Approved Baseline';
  }
  if (status === 'extracted') return 'Pending Approval';
  if (status === 'rejected') return 'Rejected';
  if (status === 'failed') return 'Failed';
  return status || 'Unknown';
}

export function ScheduleUploadSection({ project, onBaselineApproved }) {
  const [uploads, setUploads] = useState([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);
  const [approving, setApproving] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [selectedFile, setSelectedFile] = useState(null);
  const [activeDraftUpload, setActiveDraftUpload] = useState(null);
  const [draftActivities, setDraftActivities] = useState([]);
  const [draftMilestones, setDraftMilestones] = useState([]);
  const [replaceBaseline, setReplaceBaseline] = useState(true);

  const [inspectedVersionId, setInspectedVersionId] = useState(null);
  const [compareBaseId, setCompareBaseId] = useState('');
  const [compareTargetId, setCompareTargetId] = useState('');
  const [versionComparison, setVersionComparison] = useState(null);
  const [comparing, setComparing] = useState(false);

  const loadUploads = useCallback(async () => {
    if (!project?.id) return;
    setLoading(true);
    setError('');
    try {
      const list = await fetchProjectScheduleUploads(project.id);
      const normalized = Array.isArray(list) ? list : [];
      setUploads(normalized);
      if (normalized.length >= 2) {
        setCompareBaseId((prev) => prev || String(normalized[normalized.length - 1].id));
        setCompareTargetId((prev) => prev || String(normalized[0].id));
      }
      const pending = normalized.find((u) => u.status === 'extracted') || null;
      setActiveDraftUpload(pending);
      if (pending?.extracted_payload) {
        setDraftActivities(
          (pending.extracted_payload.activities || []).map((a) => ({
            ...a,
            duration_days:
              a.duration_days ||
              computeDurationDays(a.planned_start_date, a.planned_end_date) ||
              1,
          }))
        );
        setDraftMilestones(pending.extracted_payload.milestones || []);
      } else {
        setDraftActivities([]);
        setDraftMilestones([]);
      }
    } catch (err) {
      setError(err.message || 'Unable to load uploaded schedules.');
    } finally {
      setLoading(false);
    }
  }, [project?.id]);

  useEffect(() => {
    loadUploads();
  }, [loadUploads]);

  async function handleFileUpload(event) {
    event.preventDefault();
    if (!selectedFile || !project?.id || uploading) return;

    const lowerName = selectedFile.name.toLowerCase();
    if (!ALLOWED_EXTS.some((ext) => lowerName.endsWith(ext))) {
      setError('Unsupported file type. Upload a PDF (.pdf), Excel (.xlsx), or CSV (.csv) schedule.');
      return;
    }
    if (selectedFile.size <= 0 || selectedFile.size > MAX_BYTES) {
      setError('Schedule file must be non-empty and under 10 MB.');
      return;
    }

    setUploading(true);
    setError('');
    setNotice('');
    try {
      const created = await uploadProjectScheduleFile(project.id, selectedFile);
      setSelectedFile(null);
      setNotice(
        `Extracted ${created.extracted_payload?.activities?.length || 0} activities and ${
          created.extracted_payload?.milestones?.length || 0
        } milestones from "${created.original_filename}". Review and approve below before saving as baseline.`
      );
      await loadUploads();
    } catch (err) {
      setError(err.message || 'Schedule upload and extraction failed.');
    } finally {
      setUploading(false);
    }
  }

  function updateActivityRow(index, field, value) {
    setDraftActivities((prev) =>
      prev.map((item, idx) => {
        if (idx !== index) return item;
        const next = { ...item, [field]: value };
        if (field === 'planned_start_date' || field === 'planned_end_date') {
          const dur = computeDurationDays(next.planned_start_date, next.planned_end_date);
          if (dur) next.duration_days = Number(dur);
        } else if (field === 'duration_days') {
          const dNum = Number(value);
          if (Number.isInteger(dNum) && dNum >= 1 && next.planned_start_date) {
            next.planned_end_date = addDaysToIso(next.planned_start_date, dNum) || next.planned_end_date;
          }
        }
        return next;
      })
    );
  }

  function updateMilestoneRow(index, field, value) {
    setDraftMilestones((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, [field]: value } : item))
    );
  }

  function validateDraftForSubmit() {
    if (draftActivities.length === 0) {
      return 'At least one valid activity is required before approving the baseline.';
    }
    for (let i = 0; i < draftActivities.length; i += 1) {
      const a = draftActivities[i];
      if (!a.name?.trim()) return `Activity row ${i + 1} requires a name.`;
      if (!a.planned_start_date || !a.planned_end_date) {
        return `Activity "${a.name}" requires start and end dates.`;
      }
      if (a.planned_end_date < a.planned_start_date) {
        return `Activity "${a.name}" end date cannot precede start date.`;
      }
    }
    for (let i = 0; i < draftMilestones.length; i += 1) {
      const m = draftMilestones[i];
      if (!m.name?.trim() || !m.planned_date) {
        return `Milestone row ${i + 1} requires a name and planned date.`;
      }
    }
    return '';
  }

  async function handleSaveDraft() {
    if (!activeDraftUpload || savingDraft) return;
    const validationErr = validateDraftForSubmit();
    if (validationErr) {
      setError(validationErr);
      return;
    }
    setSavingDraft(true);
    setError('');
    setNotice('');
    try {
      await updateScheduleUploadDraft(project.id, activeDraftUpload.id, {
        activities: draftActivities.map((a) => ({
          name: a.name.trim(),
          description: a.description?.trim() || null,
          planned_start_date: a.planned_start_date,
          planned_end_date: a.planned_end_date,
          duration_days: Number(computeDurationDays(a.planned_start_date, a.planned_end_date) || 1),
          status: a.status || 'not_started',
        })),
        milestones: draftMilestones.map((m) => ({
          name: m.name.trim(),
          description: m.description?.trim() || null,
          planned_date: m.planned_date,
          status: m.status || 'pending',
        })),
        extraction_notes: activeDraftUpload.extracted_payload?.extraction_notes || [],
        warnings: activeDraftUpload.extracted_payload?.warnings || [],
      });
      setNotice('Saved draft edits. Approve when ready to lock the project baseline.');
      await loadUploads();
    } catch (err) {
      setError(err.message || 'Unable to save schedule draft edits.');
    } finally {
      setSavingDraft(false);
    }
  }

  async function handleApproveBaseline() {
    if (!activeDraftUpload || approving) return;
    const validationErr = validateDraftForSubmit();
    if (validationErr) {
      setError(validationErr);
      return;
    }
    setApproving(true);
    setError('');
    setNotice('');
    try {
      await approveScheduleUpload(project.id, activeDraftUpload.id, {
        activities: draftActivities.map((a) => ({
          name: a.name.trim(),
          description: a.description?.trim() || null,
          planned_start_date: a.planned_start_date,
          planned_end_date: a.planned_end_date,
          duration_days: Number(computeDurationDays(a.planned_start_date, a.planned_end_date) || 1),
          status: a.status || 'not_started',
        })),
        milestones: draftMilestones.map((m) => ({
          name: m.name.trim(),
          description: m.description?.trim() || null,
          planned_date: m.planned_date,
          status: m.status || 'pending',
        })),
        replace_existing_baseline: replaceBaseline,
      });
      setNotice('Schedule approved and saved to PostgreSQL as the planned project baseline.');
      await loadUploads();
      if (onBaselineApproved) {
        await onBaselineApproved();
      }
    } catch (err) {
      setError(err.message || 'Unable to approve schedule baseline.');
    } finally {
      setApproving(false);
    }
  }

  async function handleRejectDraft() {
    if (!activeDraftUpload || rejecting) return;
    setRejecting(true);
    setError('');
    setNotice('');
    try {
      await rejectScheduleUpload(project.id, activeDraftUpload.id);
      setNotice('Unapproved extraction discarded without altering the project baseline.');
      await loadUploads();
    } catch (err) {
      setError(err.message || 'Unable to discard schedule draft.');
    } finally {
      setRejecting(false);
    }
  }

  async function handleCompareVersions() {
    if (!project?.id || !compareBaseId || !compareTargetId || comparing) return;
    setComparing(true);
    setError('');
    try {
      const diff = await compareScheduleVersions(
        project.id,
        compareBaseId,
        compareTargetId
      );
      setVersionComparison(diff);
    } catch (err) {
      setError(err.message || 'Unable to compare schedule versions.');
    } finally {
      setComparing(false);
    }
  }

  const currentBaseline = uploads.find((u) => u.is_current_baseline) || null;
  const inspectedVersion = uploads.find((u) => u.id === inspectedVersionId) || null;

  return (
    <Panel>
      <PanelHeader
        title="Schedule Upload & Versioning"
        subtitle="Upload PDF, Excel (.xlsx), or CSV schedules. Approved versions stay immutable as revisions create new versions."
        actions={
          currentBaseline ? (
            <Badge tone="on_track">
              Baseline v{currentBaseline.version_number}
            </Badge>
          ) : uploads[0] ? (
            <Badge tone={uploadStatusTone(uploads[0])}>
              v{uploads[0].version_number} · {uploadStatusLabel(uploads[0])}
            </Badge>
          ) : null
        }
      />

      <PanelBody>
        <form className="sched-upload-form" onSubmit={handleFileUpload}>
          <div className="sched-upload-form__row">
            <label className="sched-upload-file">
              <span className="ui-field__label">Schedule File (.pdf, .xlsx, .csv · max 10 MB)</span>
              <input
                type="file"
                accept=".pdf,.xlsx,.csv,application/pdf,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                onChange={(event) => {
                  setError('');
                  setSelectedFile(event.target.files?.[0] || null);
                }}
              />
            </label>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={!selectedFile || uploading}
            >
              {uploading ? 'Extracting Schedule...' : 'Upload & Extract'}
            </Button>
          </div>
        </form>

        {notice && (
          <div className="projects-banner projects-banner--ok" role="status">
            {notice}
          </div>
        )}
        {error && (
          <div className="projects-banner projects-banner--error" role="alert">
            {error}
          </div>
        )}

        {activeDraftUpload && (
          <div className="sched-preview">
            <div className="sched-preview__banner">
              <strong>
                Unapproved Extraction Preview: {activeDraftUpload.original_filename}
              </strong>
              <span>
                Review and correct extracted dates or tasks below. Nothing is saved to the planned baseline until you click Approve &amp; Save Baseline.
              </span>
            </div>

            {activeDraftUpload.extracted_payload?.warnings?.length > 0 && (
              <ul className="sched-preview__warnings">
                {activeDraftUpload.extracted_payload.warnings.map((w, idx) => (
                  <li key={idx}>{w}</li>
                ))}
              </ul>
            )}

            <div className="sched-preview__section">
              <div className="sched-preview__section-head">
                <span className="mono">Extracted Activities ({draftActivities.length})</span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() =>
                    setDraftActivities((prev) => [
                      ...prev,
                      {
                        name: '',
                        description: '',
                        planned_start_date: project.planned_start_date,
                        planned_end_date: project.planned_end_date,
                        duration_days:
                          Number(
                            computeDurationDays(project.planned_start_date, project.planned_end_date)
                          ) || 1,
                        status: 'not_started',
                      },
                    ])
                  }
                >
                  <PlusIcon size={13} />
                  <span>Add Row</span>
                </Button>
              </div>

              <div className="sched-preview__rows">
                {draftActivities.map((act, idx) => (
                  <div key={`draft-act-${idx}`} className="sched-preview-card">
                    <div className="sched-preview-card__grid">
                      <TextInput
                        label="Activity Name"
                        value={act.name || ''}
                        onChange={(e) => updateActivityRow(idx, 'name', e.target.value)}
                      />
                      <TextInput
                        label="Description"
                        value={act.description || ''}
                        onChange={(e) => updateActivityRow(idx, 'description', e.target.value)}
                      />
                      <TextInput
                        label="Start Date"
                        type="date"
                        value={act.planned_start_date || ''}
                        onChange={(e) => updateActivityRow(idx, 'planned_start_date', e.target.value)}
                      />
                      <TextInput
                        label="End Date"
                        type="date"
                        value={act.planned_end_date || ''}
                        onChange={(e) => updateActivityRow(idx, 'planned_end_date', e.target.value)}
                      />
                      <TextInput
                        label="Duration (days)"
                        type="number"
                        min="1"
                        value={String(act.duration_days ?? '')}
                        onChange={(e) => updateActivityRow(idx, 'duration_days', e.target.value)}
                      />
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() =>
                        setDraftActivities((prev) => prev.filter((_, i) => i !== idx))
                      }
                    >
                      Remove Activity
                    </Button>
                  </div>
                ))}
              </div>
            </div>

            <div className="sched-preview__section">
              <div className="sched-preview__section-head">
                <span className="mono">Extracted Milestones ({draftMilestones.length})</span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() =>
                    setDraftMilestones((prev) => [
                      ...prev,
                      {
                        name: '',
                        description: '',
                        planned_date: project.planned_end_date,
                        status: 'pending',
                      },
                    ])
                  }
                >
                  <PlusIcon size={13} />
                  <span>Add Milestone</span>
                </Button>
              </div>

              <div className="sched-preview__rows">
                {draftMilestones.map((ms, idx) => (
                  <div key={`draft-ms-${idx}`} className="sched-preview-card">
                    <div className="sched-preview-card__grid">
                      <TextInput
                        label="Milestone Name"
                        value={ms.name || ''}
                        onChange={(e) => updateMilestoneRow(idx, 'name', e.target.value)}
                      />
                      <TextInput
                        label="Target Date"
                        type="date"
                        value={ms.planned_date || ''}
                        onChange={(e) => updateMilestoneRow(idx, 'planned_date', e.target.value)}
                      />
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() =>
                        setDraftMilestones((prev) => prev.filter((_, i) => i !== idx))
                      }
                    >
                      Remove Milestone
                    </Button>
                  </div>
                ))}
              </div>
            </div>

            <label className="sched-preview__checkbox">
              <input
                type="checkbox"
                checked={replaceBaseline}
                onChange={(e) => setReplaceBaseline(e.target.checked)}
              />
              <span>Replace unlinked draft activities &amp; milestones with this approved baseline</span>
            </label>

            <div className="sched-preview__actions">
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={approving || savingDraft}
                onClick={handleApproveBaseline}
              >
                {approving ? 'Approving...' : 'Approve & Save Baseline'}
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={savingDraft || approving}
                onClick={handleSaveDraft}
              >
                {savingDraft ? 'Saving Draft...' : 'Save Draft Edits'}
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={rejecting || approving}
                onClick={handleRejectDraft}
              >
                {rejecting ? 'Discarding...' : 'Reject'}
              </Button>
            </div>
          </div>
        )}

        {!loading && uploads.length > 0 && (
          <div className="sched-versions">
            <div className="sched-preview__section-head">
              <span className="project-card__label">Schedule Versions ({uploads.length})</span>
              {currentBaseline && (
                <span className="mono sched-versions__active">
                  Active Baseline: v{currentBaseline.version_number} (Approved{' '}
                  {currentBaseline.approved_at
                    ? new Date(currentBaseline.approved_at).toLocaleDateString()
                    : '—'}
                  )
                </span>
              )}
            </div>

            <div className="sched-versions__list">
              {uploads.map((ver) => {
                const payload = ver.approved_payload || ver.extracted_payload || {};
                const actCount = Array.isArray(payload.activities) ? payload.activities.length : 0;
                const msCount = Array.isArray(payload.milestones) ? payload.milestones.length : 0;
                const isInspected = inspectedVersion?.id === ver.id;

                return (
                  <div key={ver.id} className="sched-version-row">
                    <div className="sched-version-row__main">
                      <div className="sched-version-row__head">
                        <strong className="mono">
                          v{ver.version_number} · {ver.original_filename}
                        </strong>
                        <Badge tone={uploadStatusTone(ver)}>{uploadStatusLabel(ver)}</Badge>
                      </div>
                      <span className="mono sched-version-row__meta">
                        Uploaded by user #{ver.uploaded_by_id ?? '—'} ·{' '}
                        {new Date(ver.created_at).toLocaleDateString()} · {actCount} activities ·{' '}
                        {msCount} milestones
                        {ver.approved_at
                          ? ` · Approved ${new Date(ver.approved_at).toLocaleDateString()}`
                          : ''}
                      </span>
                    </div>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        setInspectedVersionId(isInspected ? null : ver.id)
                      }
                    >
                      {isInspected ? 'Hide Snapshot' : 'View Snapshot'}
                    </Button>
                  </div>
                );
              })}
            </div>

            {inspectedVersion && (
              <div className="sched-version-snapshot">
                <div className="sched-preview__section-head">
                  <strong className="mono">
                    Immutable Snapshot · v{inspectedVersion.version_number} (
                    {uploadStatusLabel(inspectedVersion)})
                  </strong>
                  <span className="mono">{inspectedVersion.original_filename}</span>
                </div>
                <div className="sched-version-snapshot__list">
                  {(
                    (inspectedVersion.approved_payload || inspectedVersion.extracted_payload)
                      ?.activities || []
                  ).map((act, idx) => (
                    <div key={`snap-act-${idx}`} className="sched-version-snapshot__item">
                      <strong>{act.name}</strong>
                      <span className="mono">
                        {act.planned_start_date} &rarr; {act.planned_end_date} (
                        {act.duration_days ||
                          computeDurationDays(act.planned_start_date, act.planned_end_date)}
                        d)
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {uploads.length >= 2 && (
              <div className="sched-compare-box">
                <span className="project-card__label">Compare Schedule Versions</span>
                <div className="sched-compare-box__controls">
                  <SelectInput
                    label="Base Version"
                    value={compareBaseId}
                    onChange={(e) => setCompareBaseId(e.target.value)}
                  >
                    {uploads.map((u) => (
                      <option key={`base-${u.id}`} value={u.id}>
                        v{u.version_number} · {u.original_filename} ({uploadStatusLabel(u)})
                      </option>
                    ))}
                  </SelectInput>
                  <SelectInput
                    label="Target Version"
                    value={compareTargetId}
                    onChange={(e) => setCompareTargetId(e.target.value)}
                  >
                    {uploads.map((u) => (
                      <option key={`tgt-${u.id}`} value={u.id}>
                        v{u.version_number} · {u.original_filename} ({uploadStatusLabel(u)})
                      </option>
                    ))}
                  </SelectInput>
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    disabled={comparing || !compareBaseId || !compareTargetId}
                    onClick={handleCompareVersions}
                  >
                    {comparing ? 'Comparing...' : 'Compare Versions'}
                  </Button>
                </div>

                {versionComparison && (
                  <div className="sched-compare-results">
                    <div className="sched-compare-summary mono">
                      <span>+{versionComparison.added_activities} Added</span>
                      <span>-{versionComparison.removed_activities} Removed</span>
                      <span>~{versionComparison.modified_activities} Modified</span>
                      <span>={versionComparison.unchanged_activities} Unchanged</span>
                    </div>
                    <div className="sched-compare-list">
                      {versionComparison.activity_diffs.map((item, idx) => (
                        <div key={`diff-${idx}`} className="sched-compare-item">
                          <div className="sched-version-row__head">
                            <strong>{item.name}</strong>
                            <Badge
                              tone={
                                item.change_type === 'added'
                                  ? 'on_track'
                                  : item.change_type === 'removed'
                                    ? 'delayed'
                                    : item.change_type === 'modified'
                                      ? 'at_risk'
                                      : 'neutral'
                              }
                            >
                              {item.change_type}
                            </Badge>
                          </div>
                          <span className="mono sched-version-row__meta">
                            Base:{' '}
                            {item.baseline_start_date
                              ? `${item.baseline_start_date} → ${item.baseline_end_date} (${item.baseline_duration_days}d)`
                              : '—'}{' '}
                            · Target:{' '}
                            {item.target_start_date
                              ? `${item.target_start_date} → ${item.target_end_date} (${item.target_duration_days}d)`
                              : '—'}
                            {item.duration_delta_days !== null &&
                            item.duration_delta_days !== undefined &&
                            item.duration_delta_days !== 0
                              ? ` · Δ ${item.duration_delta_days > 0 ? '+' : ''}${item.duration_delta_days}d`
                              : ''}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </PanelBody>
    </Panel>
  );
}
