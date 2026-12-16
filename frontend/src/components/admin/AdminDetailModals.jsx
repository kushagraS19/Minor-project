import { useEffect, useState } from 'react';
import {
  fetchAdminEvidenceBlob,
  fetchAdminProjectDetail,
} from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';

function formatLabel(value) {
  if (!value) return 'Unknown';
  return String(value)
    .split('_')
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1))
    .join(' ');
}

function statusTone(status) {
  if (['approved', 'completed', 'verified', 'on_track', 'active'].includes(status)) {
    return 'on_track';
  }
  if (['pending', 'pending_approval', 'at_risk', 'reupload_requested', 'extracted'].includes(status)) {
    return 'at_risk';
  }
  if (['delayed', 'flagged', 'rejected', 'failed', 'outside_geofence'].includes(status)) {
    return 'delayed';
  }
  return 'neutral';
}

export function AdminProjectDetailModal({ projectId, open, onClose }) {
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open || !projectId) return;
    let active = true;
    setLoading(true);
    setError('');
    fetchAdminProjectDetail(projectId)
      .then((res) => {
        if (active) setDetail(res);
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to inspect project.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, projectId]);

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={detail?.project?.name || `Project #${projectId || ''}`}
      subtitle={detail?.project?.location || 'Cross-project Super Admin inspection'}
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          Close
        </Button>
      }
    >
      {loading && <p className="admin-cell-sub">Loading project details...</p>}
      {error && (
        <div className="admin-banner admin-banner--error" role="alert">
          <span>{error}</span>
        </div>
      )}
      {detail && !loading && (
        <div className="admin-modal-stack">
          <div className="admin-kv-grid">
            <div className="admin-kv">
              <span className="admin-kv__label">Owner Manager</span>
              <strong>{detail.project.owner?.username}</strong>
              <span className="admin-cell-sub mono">{detail.project.owner?.email}</span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Overall Progress</span>
              <strong className="mono">{detail.project.overall_progress.toFixed(1)}%</strong>
              <span className="admin-cell-sub">
                {detail.project.planned_start_date} &rarr; {detail.project.planned_end_date}
              </span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Assigned Engineers</span>
              <span>
                {detail.project.assigned_engineers?.length
                  ? detail.project.assigned_engineers.map((e) => e.username).join(', ')
                  : 'None'}
              </span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Active Baseline</span>
              <span className="mono">
                {detail.project.current_schedule_version
                  ? `v${detail.project.current_schedule_version.version_number} (${detail.project.current_schedule_version.status})`
                  : 'No uploaded baseline'}
              </span>
            </div>
          </div>

          <strong>Activities ({detail.activities.length})</strong>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Activity</th>
                  <th>Schedule</th>
                  <th>Progress</th>
                  <th>Delay</th>
                </tr>
              </thead>
              <tbody>
                {detail.activities.map((a) => (
                  <tr key={a.id}>
                    <td>{a.name}</td>
                    <td className="mono">
                      {a.planned_start_date} &rarr; {a.planned_end_date}
                    </td>
                    <td className="mono">{a.authoritative_progress.toFixed(1)}%</td>
                    <td>
                      {a.latest_delay_status ? (
                        <Badge tone={statusTone(a.latest_delay_status)}>
                          {formatLabel(a.latest_delay_status)} ({a.latest_variance_days ?? 0}d)
                        </Badge>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Modal>
  );
}

export function AdminScheduleSnapshotModal({ schedule, open, onClose }) {
  const payload = schedule ? schedule.approved_payload || schedule.extracted_payload || {} : {};
  const activities = Array.isArray(payload.activities) ? payload.activities : [];
  const milestones = Array.isArray(payload.milestones) ? payload.milestones : [];

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={
        schedule
          ? `${schedule.project_name} · Schedule v${schedule.version_number}`
          : 'Schedule Snapshot'
      }
      subtitle={schedule ? `${schedule.original_filename} · ${formatLabel(schedule.status)}` : ''}
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          Close
        </Button>
      }
    >
      {schedule && (
        <div className="admin-modal-stack">
          <div className="admin-kv-grid">
            <div className="admin-kv">
              <span className="admin-kv__label">Uploaded By</span>
              <span>{schedule.uploaded_by?.email || '—'}</span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Approved By</span>
              <span>{schedule.approved_by?.email || 'Pending approval'}</span>
            </div>
          </div>

          <strong>Activities ({activities.length})</strong>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Start</th>
                  <th>End</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {activities.map((a, idx) => (
                  <tr key={idx}>
                    <td>{a.name}</td>
                    <td className="mono">{a.planned_start_date}</td>
                    <td className="mono">{a.planned_end_date}</td>
                    <td>{formatLabel(a.status)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {milestones.length > 0 && (
            <>
              <strong>Milestones ({milestones.length})</strong>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Milestone</th>
                      <th>Target Date</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {milestones.map((m, idx) => (
                      <tr key={idx}>
                        <td>{m.name}</td>
                        <td className="mono">{m.planned_date}</td>
                        <td>{formatLabel(m.status)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}
    </Modal>
  );
}

export function AdminEvidenceModal({ evidence, open, onClose }) {
  const [objectUrl, setObjectUrl] = useState('');
  const [loadingMedia, setLoadingMedia] = useState(false);
  const [mediaError, setMediaError] = useState('');

  useEffect(() => {
    if (!open || !evidence?.id) {
      setObjectUrl('');
      return undefined;
    }
    const controller = new AbortController();
    let createdUrl = '';
    setLoadingMedia(true);
    setMediaError('');
    fetchAdminEvidenceBlob(evidence.id, controller.signal)
      .then((blob) => {
        createdUrl = URL.createObjectURL(blob);
        setObjectUrl(createdUrl);
      })
      .catch((err) => {
        if (err?.name !== 'AbortError') {
          setMediaError(err.message || 'Unable to load media file.');
        }
      })
      .finally(() => {
        setLoadingMedia(false);
      });

    return () => {
      controller.abort();
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [open, evidence?.id]);

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={evidence?.original_filename || 'Evidence Inspection'}
      subtitle={evidence ? `${evidence.project_name} · ${evidence.activity_name}` : ''}
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          Close
        </Button>
      }
    >
      {evidence && (
        <div className="admin-modal-stack">
          <div className="admin-media-box">
            {loadingMedia && <p className="admin-cell-sub" style={{ padding: 12 }}>Loading media...</p>}
            {mediaError && <p className="admin-cell-sub" style={{ padding: 12 }}>{mediaError}</p>}
            {!loadingMedia && !mediaError && objectUrl && (
              evidence.media_type === 'video' ? (
                <video src={objectUrl} controls preload="metadata" />
              ) : (
                <img src={objectUrl} alt={evidence.original_filename} />
              )
            )}
          </div>

          <div className="admin-kv-grid">
            <div className="admin-kv">
              <span className="admin-kv__label">Uploaded By</span>
              <span>{evidence.uploaded_by?.username}</span>
              <span className="admin-cell-sub mono">{evidence.uploaded_by?.email}</span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">GPS Verification</span>
              <Badge tone={statusTone(evidence.location_verification_status)}>
                {formatLabel(evidence.location_verification_status)}
              </Badge>
              <span className="admin-cell-sub mono">
                {evidence.latitude != null
                  ? `${evidence.latitude.toFixed(5)}, ${evidence.longitude.toFixed(5)} (${Math.round(evidence.distance_meters || 0)}m)`
                  : 'No GPS coordinates'}
              </span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Manager Review</span>
              <Badge tone={statusTone(evidence.review_status)}>
                {formatLabel(evidence.review_status)}
              </Badge>
              {evidence.review_notes && (
                <span className="admin-cell-sub">{evidence.review_notes}</span>
              )}
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">File Metadata</span>
              <span className="mono">{evidence.mime_type}</span>
              <span className="admin-cell-sub mono">
                {(evidence.file_size / 1024).toFixed(1)} KB
              </span>
            </div>
          </div>
        </div>
      )}
    </Modal>
  );
}

export function AdminAnalysisDetailModal({ analysis, open, onClose }) {
  const payload = analysis?.result_payload || {};
  const components = Array.isArray(payload.components) ? payload.components : [];
  const limitations = Array.isArray(payload.visibility_limitations)
    ? payload.visibility_limitations
    : [];

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={analysis ? `Analysis Job #${analysis.job_id}` : 'AI Analysis Inspection'}
      subtitle={analysis ? `${analysis.project_name} · ${analysis.activity_name}` : ''}
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          Close
        </Button>
      }
    >
      {analysis && (
        <div className="admin-modal-stack">
          <div className="admin-banner admin-banner--warn">
            <strong>Advisory AI Output</strong>
            <span>
              AI estimates remain advisory only and do not drive official reports or delays until
              approved by the Project Manager.
            </span>
          </div>

          <div className="admin-kv-grid">
            <div className="admin-kv">
              <span className="admin-kv__label">Job Status / Provider</span>
              <span>
                {formatLabel(analysis.status)} · {analysis.provider_name}
              </span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Manager Review</span>
              <Badge tone={statusTone(analysis.ai_approval_status || 'neutral')}>
                {formatLabel(analysis.ai_approval_status || 'Not aggregated')}
              </Badge>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">AI Estimate / Confidence</span>
              <span className="mono">
                {analysis.ai_estimated_progress != null
                  ? `${analysis.ai_estimated_progress.toFixed(1)}%`
                  : 'N/A'}{' '}
                ·{' '}
                {analysis.overall_confidence != null
                  ? `${Math.round(analysis.overall_confidence * 100)}%`
                  : '—'}
              </span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Observed Stage</span>
              <span>{formatLabel(analysis.observed_stage)}</span>
            </div>
          </div>

          {payload.scene_description && (
            <div className="admin-kv">
              <span className="admin-kv__label">Scene Observation</span>
              <span>{payload.scene_description}</span>
            </div>
          )}

          {components.length > 0 && (
            <div className="admin-table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>Component</th>
                    <th>Assessable</th>
                    <th>Confidence</th>
                    <th>Observation</th>
                  </tr>
                </thead>
                <tbody>
                  {components.map((c, idx) => (
                    <tr key={idx}>
                      <td>{c.component_type}</td>
                      <td>{c.assessable ? 'Yes' : 'No'}</td>
                      <td className="mono">{Math.round((c.confidence || 0) * 100)}%</td>
                      <td>{c.visual_observation}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {limitations.length > 0 && (
            <div className="admin-kv">
              <span className="admin-kv__label">Visibility Limitations</span>
              <span>{limitations.join('; ')}</span>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}
