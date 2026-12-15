import { useCallback, useEffect, useState } from 'react';
import {
  fetchDelayExplanation,
  generateDelayExplanation,
} from '../../services/apiClient';
import {
  formatLabel,
  formatPct,
  formatTimestamp,
} from '../analysis/AnalysisDetailModals';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';
import './DelaysWorkspace.css';

export function delayStatusTone(status) {
  if (status === 'on_track') return 'on_track';
  if (status === 'at_risk') return 'at_risk';
  if (status === 'delayed') return 'delayed';
  return 'neutral';
}

export function DelayDetailModal({
  open,
  onClose,
  projectId,
  assessment,
  activity,
  activityEvidences = [],
  latestProgressRecord = null,
  isOwnerManager = false,
  onInspectEvidence,
}) {
  const [explanation, setExplanation] = useState(null);
  const [loadingExp, setLoadingExp] = useState(false);
  const [expMissing, setExpMissing] = useState(false);
  const [expError, setExpError] = useState('');
  const [generating, setGenerating] = useState(false);

  const loadExplanation = useCallback(async () => {
    if (!open || !projectId || !assessment?.id) return;
    setLoadingExp(true);
    setExpMissing(false);
    setExpError('');
    setExplanation(null);
    try {
      const data = await fetchDelayExplanation(projectId, assessment.id);
      setExplanation(data);
    } catch (err) {
      if (err.status === 404) {
        setExpMissing(true);
      } else {
        setExpError(err.message || 'Unable to load delay explanation.');
      }
    } finally {
      setLoadingExp(false);
    }
  }, [open, projectId, assessment?.id]);

  useEffect(() => {
    loadExplanation();
  }, [loadExplanation]);

  async function handleGenerateExplanation(regenerate = false) {
    if (!projectId || !assessment?.id) return;
    setGenerating(true);
    setExpError('');
    try {
      const data = await generateDelayExplanation(projectId, assessment.id, {
        topK: 5,
        regenerate,
      });
      setExplanation(data);
      setExpMissing(false);
    } catch (err) {
      setExpError(err.message || 'Could not generate delay explanation.');
    } finally {
      setGenerating(false);
    }
  }

  if (!assessment) return null;

  const hasMetrics =
    assessment.expected_progress !== null &&
    assessment.expected_progress !== undefined;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={activity?.name || `Activity #${assessment.activity_id}`}
      subtitle={`Delay Assessment #${assessment.id} · Assessed ${formatTimestamp(
        assessment.assessed_at
      )}`}
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          Close
        </Button>
      }
    >
      <div className="delay-modal-stack">
        {/* Section A: Authoritative Deterministic Delay Calculations */}
        <section className="delay-section delay-section--deterministic">
          <div className="delay-section__head">
            <div>
              <span className="delay-kv__label">Authoritative Engine</span>
              <strong className="delay-section__title">
                Rule-Based Delay Assessment
              </strong>
            </div>
            <Badge tone={delayStatusTone(assessment.status)}>
              {formatLabel(assessment.status)}
            </Badge>
          </div>

          <div className="delay-two-col">
            <div className="delay-kv">
              <span className="delay-kv__label">Estimated Variance</span>
              <strong className="delay-kv__val mono">
                {assessment.variance_days} days
              </strong>
            </div>
            <div className="delay-kv">
              <span className="delay-kv__label">Schedule Window</span>
              <span className="delay-kv__val mono">
                {activity
                  ? `${activity.planned_start_date} -> ${activity.planned_end_date}`
                  : '—'}
              </span>
            </div>
            {hasMetrics && (
              <>
                <div className="delay-kv">
                  <span className="delay-kv__label">Expected / Actual</span>
                  <span className="delay-kv__val mono">
                    {formatPct(assessment.expected_progress)} /{' '}
                    {formatPct(assessment.actual_progress)}
                  </span>
                </div>
                <div className="delay-kv">
                  <span className="delay-kv__label">Progress Gap</span>
                  <span className="delay-kv__val mono">
                    {formatPct(assessment.progress_gap)}
                  </span>
                </div>
              </>
            )}
          </div>

          {assessment.explanation && (
            <div className="delay-rule-box">
              <span className="delay-kv__label">Deterministic Rule Output</span>
              <p className="delay-copy">{assessment.explanation}</p>
            </div>
          )}

          {/* Supporting Schedule, Progress & Evidence References */}
          <div className="delay-refs-box">
            <span className="delay-kv__label">
              Supporting Progress & Evidence References
            </span>
            <div className="delay-ref-line mono">
              {latestProgressRecord ? (
                <span>
                  Latest Progress: {formatPct(latestProgressRecord.progress_percentage)} (
                  {latestProgressRecord.source === 'manual_confirmation'
                    ? 'Manager Confirmed'
                    : 'AI Estimate'}
                  )
                </span>
              ) : (
                <span>
                  Schedule Activity Progress:{' '}
                  {activity ? formatPct(activity.progress) : '—'}
                </span>
              )}
            </div>

            {activityEvidences.length > 0 ? (
              <div className="delay-ev-pills">
                {activityEvidences.map((ev) => (
                  <Button
                    key={ev.id}
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      onClose();
                      onInspectEvidence(ev.id);
                    }}
                  >
                    Evidence #{ev.id}: {ev.original_filename}
                  </Button>
                ))}
              </div>
            ) : (
              <p className="delay-muted">No evidence uploaded for this activity yet.</p>
            )}
          </div>
        </section>

        {/* Section B: Explanatory RAG + LLM Context (Non-Authoritative) */}
        <section className="delay-section delay-section--explanatory">
          <div className="delay-section__head">
            <div>
              <span className="delay-kv__label">Advisory Explanation (Non-Authoritative)</span>
              <strong className="delay-section__title">
                RAG-Grounded Diagnostic Context
              </strong>
            </div>
            {explanation && (
              <Badge
                tone={explanation.status === 'completed' ? 'blueprint' : 'delayed'}
              >
                {formatLabel(explanation.status)}
              </Badge>
            )}
          </div>

          {loadingExp && (
            <p className="delay-muted">Checking stored RAG/LLM explanation...</p>
          )}

          {expError && (
            <div className="delay-alert delay-alert--error" role="alert">
              <span>{expError}</span>
              <Button variant="secondary" size="sm" onClick={loadExplanation}>
                Retry
              </Button>
            </div>
          )}

          {!loadingExp && expMissing && !explanation && (
            <div className="delay-exp-empty">
              <p className="delay-muted">
                No RAG/LLM explanation has been generated for this delay assessment yet.
                Numerical delay variance and status above remain authoritative.
              </p>
              {isOwnerManager && (
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  disabled={generating}
                  onClick={() => handleGenerateExplanation(false)}
                >
                  {generating ? 'Generating Explanation...' : 'Generate RAG Explanation'}
                </Button>
              )}
            </div>
          )}

          {!loadingExp && explanation && (
            <div className="delay-exp-body">
              <div className="delay-two-col">
                <div className="delay-kv">
                  <span className="delay-kv__label">Provider / Model</span>
                  <span className="delay-kv__val mono">
                    {explanation.provider_name} · {explanation.model_name}
                  </span>
                </div>
                <div className="delay-kv">
                  <span className="delay-kv__label">Generated / Prompt</span>
                  <span className="delay-kv__val mono">
                    {formatTimestamp(explanation.generated_at)} ({explanation.prompt_version})
                  </span>
                </div>
              </div>

              {explanation.error_message && (
                <div className="delay-alert delay-alert--error">
                  {explanation.error_message}
                </div>
              )}

              {explanation.summary_explanation && (
                <div className="delay-rule-box">
                  <span className="delay-kv__label">Summary Explanation</span>
                  <p className="delay-copy">{explanation.summary_explanation}</p>
                </div>
              )}

              {explanation.contributing_factors?.length > 0 && (
                <div>
                  <span className="delay-kv__label">Contributing Factors</span>
                  <ul className="delay-bullets">
                    {explanation.contributing_factors.map((f, i) => (
                      <li key={i}>{f}</li>
                    ))}
                  </ul>
                </div>
              )}

              {explanation.missing_information?.length > 0 && (
                <div>
                  <span className="delay-kv__label">Missing Information</span>
                  <ul className="delay-bullets">
                    {explanation.missing_information.map((m, i) => (
                      <li key={i}>{m}</li>
                    ))}
                  </ul>
                </div>
              )}

              {explanation.suggested_actions?.length > 0 && (
                <div>
                  <span className="delay-kv__label">Suggested Actions</span>
                  <ul className="delay-bullets">
                    {explanation.suggested_actions.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                </div>
              )}

              {explanation.retrieved_sources?.length > 0 && (
                <div>
                  <span className="delay-kv__label">
                    Retrieved Project Records ({explanation.retrieved_sources.length})
                  </span>
                  <div className="delay-source-list">
                    {explanation.retrieved_sources.map((src, idx) => (
                      <div
                        key={`${src.source_type}-${src.source_id}-${idx}`}
                        className="delay-source-chip mono"
                      >
                        <span>
                          {src.source_type} #{src.source_id} · sim{' '}
                          {Number(src.similarity).toFixed(2)}
                        </span>
                        {src.source_type === 'evidence' && (
                          <button
                            type="button"
                            className="delay-source-link"
                            onClick={() => {
                              onClose();
                              onInspectEvidence(src.source_id);
                            }}
                          >
                            Inspect
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {isOwnerManager && (
                <div className="delay-exp-actions">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={generating}
                    onClick={() => handleGenerateExplanation(true)}
                  >
                    {generating ? 'Regenerating...' : 'Regenerate Explanation'}
                  </Button>
                </div>
              )}
            </div>
          )}
        </section>
      </div>
    </Modal>
  );
}
