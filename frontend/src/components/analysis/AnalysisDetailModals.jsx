import { useEffect, useState } from 'react';
import {
  fetchEvidenceDetail,
  fetchEvidenceMediaBlob,
} from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';
import './AnalysisWorkspace.css';

export function formatLabel(raw) {
  if (!raw) return '—';
  return String(raw)
    .split('_')
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

export function formatTimestamp(iso) {
  if (!iso) return '—';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString();
}

export function formatPct(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
  return `${Number(val).toFixed(1)}%`;
}

export function formatRatioPct(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
  return `${Math.round(Number(val) * 100)}%`;
}

export function EvidenceInspectModal({ open, onClose, projectId, evidenceId }) {
  const [detail, setDetail] = useState(null);
  const [mediaUrl, setMediaUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open || !projectId || !evidenceId) return undefined;
    const controller = new AbortController();
    let createdUrl = '';
    setLoading(true);
    setError('');
    setDetail(null);
    setMediaUrl('');

    Promise.all([
      fetchEvidenceDetail(projectId, evidenceId),
      fetchEvidenceMediaBlob(projectId, evidenceId, controller.signal),
    ])
      .then(([meta, blob]) => {
        createdUrl = URL.createObjectURL(blob);
        setDetail(meta);
        setMediaUrl(createdUrl);
      })
      .catch((err) => {
        if (err?.name === 'AbortError') return;
        setError(err?.message || 'Unable to load associated evidence.');
      })
      .finally(() => setLoading(false));

    return () => {
      controller.abort();
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [open, projectId, evidenceId]);

  const statusTone =
    detail?.location_verification_status === 'verified'
      ? 'on_track'
      : detail?.location_verification_status === 'rejected' ||
          detail?.location_verification_status === 'outside_geofence'
        ? 'delayed'
        : 'at_risk';

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={detail?.original_filename || `Evidence #${evidenceId ?? ''}`}
      subtitle="Associated construction media and authoritative GPS verification record."
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          Close
        </Button>
      }
    >
      {loading && <p className="analysis-empty">Loading associated evidence...</p>}
      {error && (
        <div className="analysis-alert analysis-alert--error" role="alert">
          {error}
        </div>
      )}
      {!loading && !error && detail && (
        <div className="analysis-modal-stack">
          {mediaUrl &&
            (detail.media_type === 'video' ? (
              <video
                src={mediaUrl}
                controls
                playsInline
                className="analysis-media-preview"
              />
            ) : (
              <img
                src={mediaUrl}
                alt={detail.original_filename}
                className="analysis-media-preview"
              />
            ))}

          <div className="analysis-two-col">
            <div className="analysis-kv">
              <span className="analysis-kv__label">GPS Status</span>
              <Badge tone={statusTone}>
                {formatLabel(detail.location_verification_status)}
              </Badge>
            </div>
            <div className="analysis-kv">
              <span className="analysis-kv__label">GPS Accuracy</span>
              <span className="analysis-kv__val mono">
                {detail.gps_accuracy_meters !== null &&
                detail.gps_accuracy_meters !== undefined
                  ? `±${detail.gps_accuracy_meters} m`
                  : 'N/A'}
              </span>
            </div>
            <div className="analysis-kv">
              <span className="analysis-kv__label">Coordinates</span>
              <span className="analysis-kv__val mono">
                {detail.latitude !== null && detail.longitude !== null
                  ? `${detail.latitude.toFixed(5)}, ${detail.longitude.toFixed(5)}`
                  : 'N/A'}
              </span>
            </div>
            <div className="analysis-kv">
              <span className="analysis-kv__label">Verified At</span>
              <span className="analysis-kv__val mono">
                {formatTimestamp(detail.verified_at)}
              </span>
            </div>
          </div>
        </div>
      )}
    </Modal>
  );
}

export function AnalysisResultDetailModal({
  open,
  onClose,
  result,
  activityName,
  progressPair,
  onInspectEvidence,
}) {
  if (!result) return null;

  const vision = result.result || {};
  const agg = result.progress_aggregation;
  const components = Array.isArray(vision.components) ? vision.components : [];
  const componentEstimates = Array.isArray(agg?.component_estimates)
    ? agg.component_estimates
    : [];

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={`Analysis Result #${result.id}`}
      subtitle={`${activityName || `Activity #${result.activity_id ?? '—'}`} · ${formatLabel(
        vision.observed_stage
      )}`}
      footer={
        <>
          {result.evidence_id && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                onClose();
                onInspectEvidence(result.evidence_id);
              }}
            >
              Inspect Evidence
            </Button>
          )}
          <Button variant="primary" size="sm" onClick={onClose}>
            Close
          </Button>
        </>
      }
    >
      <div className="analysis-modal-stack">
        {/* Provider & Model Metadata */}
        <div className="analysis-two-col">
          <div className="analysis-kv">
            <span className="analysis-kv__label">Provider / Model</span>
            <span className="analysis-kv__val mono">
              {vision.provider_name || '—'} ·{' '}
              {vision.model_name || result.model_version || '—'}
            </span>
          </div>
          <div className="analysis-kv">
            <span className="analysis-kv__label">Model Confidence</span>
            <span className="analysis-kv__val mono">
              {formatRatioPct(vision.overall_confidence ?? result.confidence)}
            </span>
          </div>
          <div className="analysis-kv">
            <span className="analysis-kv__label">Observed Stage</span>
            <span className="analysis-kv__val">{formatLabel(vision.observed_stage)}</span>
          </div>
          <div className="analysis-kv">
            <span className="analysis-kv__label">Analyzed At</span>
            <span className="analysis-kv__val mono">
              {formatTimestamp(result.created_at)}
            </span>
          </div>
        </div>

        {/* Scene Description */}
        {vision.scene_description && (
          <div className="analysis-box">
            <span className="analysis-kv__label">Scene Observation</span>
            <p className="analysis-box__copy">{vision.scene_description}</p>
          </div>
        )}

        {/* AI Estimate vs Manager Confirmed Progress */}
        <div className="analysis-box">
          <span className="analysis-kv__label">Progress Authority Comparison</span>
          <div className="analysis-two-col analysis-authority-grid">
            <div className="analysis-authority-card analysis-authority-card--ai">
              <span className="analysis-kv__label">AI Estimate (Non-Authoritative)</span>
              <strong className="analysis-authority-card__val mono">
                {agg?.status === 'estimated'
                  ? formatPct(agg.estimated_progress)
                  : progressPair?.aiEstimate
                    ? formatPct(progressPair.aiEstimate.progress_percentage)
                    : 'Not Estimated'}
              </strong>
              <span className="analysis-authority-card__meta">
                {agg?.status === 'insufficient_evidence'
                  ? 'Insufficient visual coverage'
                  : progressPair?.aiEstimate
                    ? `Recorded ${formatTimestamp(progressPair.aiEstimate.recorded_at)}`
                    : 'From vision aggregation'}
              </span>
            </div>
            <div className="analysis-authority-card analysis-authority-card--manual">
              <span className="analysis-kv__label">Manager Confirmed (Authoritative)</span>
              <strong className="analysis-authority-card__val mono">
                {progressPair?.manualConfirmation
                  ? formatPct(progressPair.manualConfirmation.progress_percentage)
                  : 'None Recorded'}
              </strong>
              <span className="analysis-authority-card__meta">
                {progressPair?.manualConfirmation
                  ? `Confirmed ${formatTimestamp(
                      progressPair.manualConfirmation.recorded_at
                    )}`
                  : 'No manual confirmation for this activity'}
              </span>
            </div>
          </div>
        </div>

        {/* Detected Components */}
        <div className="analysis-box">
          <span className="analysis-kv__label">
            Detected Construction Components ({components.length})
          </span>
          {components.length === 0 ? (
            <p className="analysis-box__copy">No component observations recorded.</p>
          ) : (
            <div className="analysis-comp-list">
              {components.map((comp, idx) => (
                <div key={`${comp.component_type}-${idx}`} className="analysis-comp-item">
                  <div className="analysis-comp-item__head">
                    <strong>{comp.component_type}</strong>
                    <div className="analysis-badges">
                      <Badge tone={comp.assessable ? 'on_track' : 'at_risk'}>
                        {comp.assessable ? 'Assessable' : 'Limited'}
                      </Badge>
                      <span className="mono analysis-comp-conf">
                        {formatRatioPct(comp.confidence)}
                      </span>
                    </div>
                  </div>
                  <p className="analysis-comp-item__obs">{comp.visual_observation}</p>
                  {comp.evidence_refs?.length > 0 && (
                    <div className="analysis-chips mono">
                      {comp.evidence_refs.map((ref) => (
                        <span key={ref} className="analysis-chip">
                          {ref}
                        </span>
                      ))}
                    </div>
                  )}
                  {comp.visibility_limitations?.length > 0 && (
                    <ul className="analysis-notes">
                      {comp.visibility_limitations.map((lim, i) => (
                        <li key={i}>{lim}</li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Uncertainty & Visibility Limitations */}
        {(vision.cannot_assess_reason ||
          vision.visibility_limitations?.length > 0 ||
          vision.missing_visual_evidence?.length > 0) && (
          <div className="analysis-box analysis-box--warn">
            <span className="analysis-kv__label">
              Uncertainty & Visibility Limitations
            </span>
            {vision.cannot_assess_reason && (
              <p className="analysis-box__copy">{vision.cannot_assess_reason}</p>
            )}
            {vision.visibility_limitations?.length > 0 && (
              <ul className="analysis-notes">
                {vision.visibility_limitations.map((item, idx) => (
                  <li key={`lim-${idx}`}>{item}</li>
                ))}
              </ul>
            )}
            {vision.missing_visual_evidence?.length > 0 && (
              <ul className="analysis-notes">
                {vision.missing_visual_evidence.map((item, idx) => (
                  <li key={`miss-${idx}`}>Missing evidence: {item}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Evidence Refs & Video Timestamps */}
        {vision.evidence_refs?.length > 0 && (
          <div className="analysis-box">
            <span className="analysis-kv__label">Evidence & Frame References</span>
            <div className="analysis-chips mono">
              {vision.evidence_refs.map((ref, idx) => {
                const ts = vision.frame_timestamps_seconds?.[idx];
                return (
                  <span key={`${ref}-${idx}`} className="analysis-chip">
                    {ref}
                    {ts !== null && ts !== undefined ? ` (${ts}s)` : ''}
                  </span>
                );
              })}
            </div>
          </div>
        )}

        {/* Deterministic Progress Aggregation Diagnostics */}
        {agg && (
          <div className="analysis-box">
            <div className="analysis-comp-item__head">
              <span className="analysis-kv__label">
                Deterministic Progress Aggregation Diagnostics
              </span>
              <Badge
                tone={
                  agg.status === 'estimated'
                    ? 'on_track'
                    : agg.status === 'insufficient_evidence'
                      ? 'at_risk'
                      : 'delayed'
                }
              >
                {formatLabel(agg.status)}
              </Badge>
            </div>

            <div className="analysis-two-col">
              <div className="analysis-kv">
                <span className="analysis-kv__label">Observed Weight</span>
                <span className="analysis-kv__val mono">
                  {formatRatioPct(agg.observed_weight_ratio)}
                </span>
              </div>
              <div className="analysis-kv">
                <span className="analysis-kv__label">Effective Coverage</span>
                <span className="analysis-kv__val mono">
                  {formatRatioPct(agg.effective_coverage_ratio)}
                </span>
              </div>
              <div className="analysis-kv">
                <span className="analysis-kv__label">Missing Weight</span>
                <span className="analysis-kv__val mono">
                  {formatRatioPct(agg.missing_or_unassessable_weight_ratio)}
                </span>
              </div>
              <div className="analysis-kv">
                <span className="analysis-kv__label">Assessable Count</span>
                <span className="analysis-kv__val mono">
                  {agg.assessable_component_count ?? '—'}
                </span>
              </div>
            </div>

            {agg.remaining_work_estimate && (
              <p className="analysis-box__copy">
                <strong>Remaining work:</strong> {agg.remaining_work_estimate}
              </p>
            )}
            {agg.calculation_summary && (
              <p className="analysis-box__copy">{agg.calculation_summary}</p>
            )}
            {agg.error && (
              <p className="analysis-box__copy analysis-text-error">{agg.error}</p>
            )}
            {agg.insufficiency_reasons?.length > 0 && (
              <ul className="analysis-notes">
                {agg.insufficiency_reasons.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            )}
            {agg.uncertainty_notes?.length > 0 && (
              <ul className="analysis-notes">
                {agg.uncertainty_notes.map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            )}

            {componentEstimates.length > 0 && (
              <div className="analysis-comp-list">
                {componentEstimates.map((est, idx) => (
                  <div
                    key={`${est.component_type}-est-${idx}`}
                    className="analysis-est-row mono"
                  >
                    <span>
                      {est.component_type} ({formatLabel(est.assessability_status)})
                    </span>
                    <span>
                      {est.estimated_progress !== null &&
                      est.estimated_progress !== undefined
                        ? formatPct(est.estimated_progress)
                        : 'N/A'}{' '}
                      · w={est.weight} / eff={est.effective_weight}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}
