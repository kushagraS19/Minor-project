import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  fetchActivityProgressHistory,
  fetchProjectActivities,
  fetchProjectAnalysisJobs,
  fetchProjectAnalysisResults,
  fetchProjectEvidence,
  fetchProjectsForUser,
  requestEvidenceAnalysis,
} from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { PlusIcon } from '../ui/Icons';
import { SelectInput } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import {
  AnalysisResultDetailModal,
  EvidenceInspectModal,
  formatLabel,
  formatPct,
  formatRatioPct,
  formatTimestamp,
} from './AnalysisDetailModals';
import './AnalysisWorkspace.css';

function jobStatusTone(status) {
  if (status === 'completed') return 'on_track';
  if (status === 'failed') return 'delayed';
  if (status === 'processing') return 'blueprint';
  return 'at_risk';
}

export function AnalysisWorkspace() {
  const { user, isAuthenticated } = useAuthSession();
  const isEngineer = user?.role === 'site_engineer';

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [filterActivityId, setFilterActivityId] = useState('');
  const [activities, setActivities] = useState([]);
  const [evidences, setEvidences] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [results, setResults] = useState([]);
  const [activityProgressMap, setActivityProgressMap] = useState({});

  const [loadingProjects, setLoadingProjects] = useState(false);
  const [loadingData, setLoadingData] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Inspect modals
  const [inspectEvidenceId, setInspectEvidenceId] = useState(null);
  const [detailResult, setDetailResult] = useState(null);

  // Explicit engineer-triggered analysis modal (never automatic)
  const [requestModalOpen, setRequestModalOpen] = useState(false);
  const [requestEvidenceId, setRequestEvidenceId] = useState('');
  const [requestExecuteNow, setRequestExecuteNow] = useState(true);
  const [requestSubmitting, setRequestSubmitting] = useState(false);
  const [requestError, setRequestError] = useState('');

  const loadProjects = useCallback(async () => {
    if (!isAuthenticated || !user?.role) return;
    setLoadingProjects(true);
    setError('');
    try {
      const list = await fetchProjectsForUser(user.role);
      const normalized = Array.isArray(list) ? list : [];
      setProjects(normalized);
      if (normalized.length > 0) {
        setSelectedProjectId((prev) =>
          prev && normalized.some((p) => String(p.id) === String(prev))
            ? prev
            : String(normalized[0].id)
        );
      }
    } catch (err) {
      setError(err.message || 'Unable to load accessible projects.');
    } finally {
      setLoadingProjects(false);
    }
  }, [isAuthenticated, user?.role]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const loadProjectAnalysis = useCallback(async () => {
    if (!isAuthenticated || !selectedProjectId) {
      setActivities([]);
      setEvidences([]);
      setJobs([]);
      setResults([]);
      setActivityProgressMap({});
      return;
    }

    setLoadingData(true);
    setError('');
    try {
      const [actList, evList, jobList, resultList] = await Promise.all([
        fetchProjectActivities(selectedProjectId),
        fetchProjectEvidence(selectedProjectId),
        fetchProjectAnalysisJobs(selectedProjectId),
        fetchProjectAnalysisResults(selectedProjectId, {
          activityId: filterActivityId || undefined,
        }),
      ]);

      const nextActivities = Array.isArray(actList) ? actList : [];
      const nextEvidences = Array.isArray(evList) ? evList : [];
      const nextJobs = Array.isArray(jobList) ? jobList : [];
      const nextResults = Array.isArray(resultList) ? resultList : [];

      setActivities(nextActivities);
      setEvidences(nextEvidences);
      setJobs(nextJobs);
      setResults(nextResults);

      // Load progress history per referenced activity to distinguish AI estimate vs manager confirmation
      const activityIds = Array.from(
        new Set(
          nextResults
            .map((r) => r.activity_id)
            .filter((id) => id !== null && id !== undefined)
        )
      );
      if (activityIds.length > 0) {
        const histories = await Promise.all(
          activityIds.map(async (actId) => {
            try {
              const records = await fetchActivityProgressHistory(
                selectedProjectId,
                actId
              );
              const sorted = Array.isArray(records) ? records : [];
              const aiRecords = sorted.filter((rec) => rec.source === 'ai_estimate');
              const manualRecords = sorted.filter(
                (rec) => rec.source === 'manual_confirmation'
              );
              const aiEstimate =
                aiRecords.length > 0 ? aiRecords[aiRecords.length - 1] : null;
              const manualConfirmation =
                manualRecords.length > 0
                  ? manualRecords[manualRecords.length - 1]
                  : null;
              return [actId, { aiEstimate, manualConfirmation }];
            } catch {
              return [actId, { aiEstimate: null, manualConfirmation: null }];
            }
          })
        );
        setActivityProgressMap(Object.fromEntries(histories));
      } else {
        setActivityProgressMap({});
      }
    } catch (err) {
      setError(err.message || 'Unable to load analysis jobs and results.');
    } finally {
      setLoadingData(false);
    }
  }, [isAuthenticated, selectedProjectId, filterActivityId]);

  useEffect(() => {
    loadProjectAnalysis();
  }, [loadProjectAnalysis]);

  const activityMap = useMemo(() => {
    const map = {};
    activities.forEach((a) => {
      map[a.id] = a;
    });
    return map;
  }, [activities]);

  const evidenceMap = useMemo(() => {
    const map = {};
    evidences.forEach((ev) => {
      map[ev.id] = ev;
    });
    return map;
  }, [evidences]);

  const filteredJobs = useMemo(() => {
    const base = filterActivityId
      ? jobs.filter((j) => String(j.activity_id) === String(filterActivityId))
      : jobs;
    return [...base].sort((a, b) => (b.id || 0) - (a.id || 0));
  }, [jobs, filterActivityId]);

  const summary = useMemo(() => {
    const completedJobs = filteredJobs.filter((j) => j.status === 'completed').length;
    const failedJobs = filteredJobs.filter((j) => j.status === 'failed').length;
    const estimatedResults = results.filter(
      (r) => r.progress_aggregation?.status === 'estimated'
    ).length;
    return {
      totalJobs: filteredJobs.length,
      completedJobs,
      failedJobs,
      totalResults: results.length,
      estimatedResults,
    };
  }, [filteredJobs, results]);

  async function handleManualRequestAnalysis(event) {
    event.preventDefault();
    setRequestError('');
    if (!requestEvidenceId) {
      setRequestError('Select an uploaded evidence record to analyze.');
      return;
    }

    setRequestSubmitting(true);
    try {
      const createdJob = await requestEvidenceAnalysis(
        selectedProjectId,
        requestEvidenceId,
        requestExecuteNow
      );
      setRequestModalOpen(false);
      setNotice(
        `Analysis job #${createdJob.id} finished with status "${createdJob.status}".`
      );
      await loadProjectAnalysis();
    } catch (err) {
      setRequestError(err.message || 'Unable to request analysis for this evidence.');
    } finally {
      setRequestSubmitting(false);
    }
  }

  if (!isAuthenticated) {
    return (
      <Panel>
        <PanelHeader
          title="AI Construction Analysis"
          subtitle="Sign in to inspect vision analysis jobs, detected RCC components, and deterministic progress aggregation."
          actions={<Badge tone="blueprint">Auth Required</Badge>}
        />
        <PanelBody>
          <div className="analysis-auth-gate">
            <p className="analysis-empty">
              Your session is currently signed out. Sign in with a Project Manager or Site
              Engineer account to inspect project-scoped analysis records.
            </p>
            <div className="analysis-auth-actions">
              <Link to="/login">
                <Button variant="primary" size="sm">
                  Sign in
                </Button>
              </Link>
              <Link to="/register">
                <Button variant="secondary" size="sm">
                  Create Account
                </Button>
              </Link>
            </div>
          </div>
        </PanelBody>
      </Panel>
    );
  }

  return (
    <div className="analysis-workspace">
      <Panel>
        <PanelHeader
          title="AI Construction Analysis"
          subtitle="Inspect vision analysis jobs, detected components, uncertainty notes, and deterministic progress aggregation."
          actions={
            <div className="analysis-badges">
              <Badge tone="blueprint">
                {isEngineer ? 'Site Engineer' : 'Project Manager'}
              </Badge>
              {isEngineer && selectedProjectId && evidences.length > 0 && (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => {
                    setRequestEvidenceId(String(evidences[0].id));
                    setRequestError('');
                    setRequestModalOpen(true);
                  }}
                >
                  <PlusIcon size={14} />
                  <span>Request Analysis</span>
                </Button>
              )}
            </div>
          }
        />

        <PanelBody>
          {notice && (
            <div className="analysis-alert analysis-alert--ok" role="status">
              <span>{notice}</span>
            </div>
          )}

          {error && (
            <div className="analysis-alert analysis-alert--error" role="alert">
              <span>{error}</span>
              <Button variant="secondary" size="sm" onClick={loadProjectAnalysis}>
                Retry
              </Button>
            </div>
          )}

          <div className="analysis-filters">
            <SelectInput
              label="Project"
              value={selectedProjectId}
              disabled={loadingProjects || projects.length === 0}
              onChange={(event) => {
                setSelectedProjectId(event.target.value);
                setFilterActivityId('');
                setNotice('');
              }}
            >
              {projects.length === 0 ? (
                <option value="">No accessible projects</option>
              ) : (
                projects.map((proj) => (
                  <option key={proj.id} value={proj.id}>
                    {proj.name}
                  </option>
                ))
              )}
            </SelectInput>

            <SelectInput
              label="Activity Filter"
              value={filterActivityId}
              disabled={activities.length === 0}
              onChange={(event) => setFilterActivityId(event.target.value)}
            >
              <option value="">All Activities</option>
              {activities.map((act) => (
                <option key={act.id} value={act.id}>
                  {act.name}
                </option>
              ))}
            </SelectInput>
          </div>

          {/* Compact 2-column metrics */}
          <div className="analysis-summary-grid">
            <div className="analysis-stat">
              <span className="analysis-kv__label">Analysis Jobs</span>
              <strong className="analysis-stat__val mono">{summary.totalJobs}</strong>
            </div>
            <div className="analysis-stat">
              <span className="analysis-kv__label">Completed / Failed</span>
              <strong className="analysis-stat__val mono">
                {summary.completedJobs} / {summary.failedJobs}
              </strong>
            </div>
            <div className="analysis-stat">
              <span className="analysis-kv__label">Vision Results</span>
              <strong className="analysis-stat__val mono">{summary.totalResults}</strong>
            </div>
            <div className="analysis-stat">
              <span className="analysis-kv__label">Estimated</span>
              <strong className="analysis-stat__val mono">{summary.estimatedResults}</strong>
            </div>
          </div>
        </PanelBody>
      </Panel>

      {/* Vision Analysis Results */}
      <Panel>
        <PanelHeader
          title="Vision Analysis Results"
          subtitle="Structured component observations, evidence refs, limitations, and AI vs manager progress."
          actions={<Badge tone="neutral">{results.length} Results</Badge>}
        />
        <PanelBody>
          {loadingData ? (
            <p className="analysis-empty">Loading vision analysis results...</p>
          ) : results.length === 0 ? (
            <p className="analysis-empty">
              No persisted vision analysis results for this project yet.
            </p>
          ) : (
            <div className="analysis-list">
              {results.map((res) => {
                const vision = res.result || {};
                const agg = res.progress_aggregation;
                const progressPair = activityProgressMap[res.activity_id] || null;
                const components = Array.isArray(vision.components)
                  ? vision.components
                  : [];
                const assessableCount = components.filter((c) => c.assessable).length;
                const limitationsCount =
                  (vision.visibility_limitations?.length || 0) +
                  (vision.missing_visual_evidence?.length || 0);

                return (
                  <article key={res.id} className="analysis-card">
                    <div className="analysis-card__top">
                      <div>
                        <strong className="analysis-card__title">
                          {activityMap[res.activity_id]?.name ||
                            `Activity #${res.activity_id ?? '—'}`}
                        </strong>
                        <span className="analysis-card__sub mono">
                          Result #{res.id} ·{' '}
                          {vision.provider_name || 'provider'} /{' '}
                          {vision.model_name || res.model_version || 'model'} ·{' '}
                          {formatLabel(vision.media_type || res.analysis_type)}
                        </span>
                      </div>
                      <div className="analysis-badges">
                        <Badge tone="blueprint">
                          {formatLabel(vision.observed_stage)}
                        </Badge>
                        {agg && (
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
                        )}
                      </div>
                    </div>

                    {vision.scene_description && (
                      <p className="analysis-card__desc">{vision.scene_description}</p>
                    )}

                    {/* AI Estimated vs Manager Confirmed Progress */}
                    <div className="analysis-two-col">
                      <div className="analysis-kv analysis-kv--ai">
                        <span className="analysis-kv__label">AI Estimate</span>
                        <span className="analysis-kv__val mono">
                          {agg?.status === 'estimated'
                            ? formatPct(agg.estimated_progress)
                            : progressPair?.aiEstimate
                              ? formatPct(progressPair.aiEstimate.progress_percentage)
                              : 'Insufficient evidence'}
                        </span>
                      </div>
                      <div className="analysis-kv analysis-kv--manual">
                        <span className="analysis-kv__label">Manager Confirmed</span>
                        <span className="analysis-kv__val mono">
                          {progressPair?.manualConfirmation
                            ? `${formatPct(
                                progressPair.manualConfirmation.progress_percentage
                              )} (Authoritative)`
                            : 'Not confirmed'}
                        </span>
                      </div>
                    </div>

                    <div className="analysis-two-col">
                      <div className="analysis-kv">
                        <span className="analysis-kv__label">Components / Conf.</span>
                        <span className="analysis-kv__val mono">
                          {assessableCount}/{components.length} assessable ·{' '}
                          {formatRatioPct(vision.overall_confidence ?? res.confidence)}
                        </span>
                      </div>
                      <div className="analysis-kv">
                        <span className="analysis-kv__label">Limitations / Coverage</span>
                        <span className="analysis-kv__val mono">
                          {limitationsCount} notes ·{' '}
                          {agg
                            ? formatRatioPct(agg.effective_coverage_ratio)
                            : '—'}
                        </span>
                      </div>
                    </div>

                    {vision.evidence_refs?.length > 0 && (
                      <div className="analysis-chips mono">
                        {vision.evidence_refs.slice(0, 4).map((ref) => (
                          <span key={ref} className="analysis-chip">
                            {ref}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="analysis-card__actions">
                      {res.evidence_id && (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setInspectEvidenceId(res.evidence_id)}
                        >
                          Inspect Evidence
                        </Button>
                      )}
                      <Button
                        variant="primary"
                        size="sm"
                        onClick={() => setDetailResult(res)}
                      >
                        Details & Diagnostics
                      </Button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* Analysis Jobs Status List */}
      <Panel>
        <PanelHeader
          title="Analysis Jobs"
          subtitle="Execution lifecycle, provider attribution, timestamps, and failure reasons."
          actions={<Badge tone="neutral">{filteredJobs.length} Jobs</Badge>}
        />
        <PanelBody>
          {loadingData ? (
            <p className="analysis-empty">Loading project analysis jobs...</p>
          ) : filteredJobs.length === 0 ? (
            <p className="analysis-empty">
              No analysis jobs requested for this project yet.
            </p>
          ) : (
            <div className="analysis-list">
              {filteredJobs.map((job) => {
                const ev = evidenceMap[job.evidence_id];
                const act = activityMap[job.activity_id];
                return (
                  <article key={job.id} className="analysis-job-row">
                    <div className="analysis-card__top">
                      <div>
                        <strong className="analysis-card__title">
                          Job #{job.id} · {ev?.original_filename || `Evidence #${job.evidence_id}`}
                        </strong>
                        <span className="analysis-card__sub mono">
                          {act?.name || `Activity #${job.activity_id}`} · Provider:{' '}
                          {job.provider_name}
                        </span>
                      </div>
                      <Badge tone={jobStatusTone(job.status)}>
                        {formatLabel(job.status)}
                      </Badge>
                    </div>

                    {job.failure_reason && (
                      <div className="analysis-alert analysis-alert--error">
                        {job.failure_reason}
                      </div>
                    )}

                    <div className="analysis-two-col">
                      <div className="analysis-kv">
                        <span className="analysis-kv__label">Requested</span>
                        <span className="analysis-kv__val mono">
                          {formatTimestamp(job.created_at)}
                        </span>
                      </div>
                      <div className="analysis-kv">
                        <span className="analysis-kv__label">Completed</span>
                        <span className="analysis-kv__val mono">
                          {formatTimestamp(job.completed_at)}
                        </span>
                      </div>
                    </div>

                    <div className="analysis-card__actions">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => setInspectEvidenceId(job.evidence_id)}
                      >
                        Inspect Evidence
                      </Button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* Modals */}
      <AnalysisResultDetailModal
        open={Boolean(detailResult)}
        onClose={() => setDetailResult(null)}
        result={detailResult}
        activityName={
          detailResult ? activityMap[detailResult.activity_id]?.name : ''
        }
        progressPair={
          detailResult ? activityProgressMap[detailResult.activity_id] : null
        }
        onInspectEvidence={(evId) => setInspectEvidenceId(evId)}
      />

      <EvidenceInspectModal
        open={Boolean(inspectEvidenceId)}
        onClose={() => setInspectEvidenceId(null)}
        projectId={selectedProjectId}
        evidenceId={inspectEvidenceId}
      />

      {isEngineer && (
        <Modal
          open={requestModalOpen}
          onClose={() => setRequestModalOpen(false)}
          title="Request Vision Analysis"
          subtitle="Manually trigger vision analysis for uploaded project evidence."
          footer={
            <>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setRequestModalOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                form="request-analysis-form"
                variant="primary"
                size="sm"
                disabled={requestSubmitting || !requestEvidenceId}
              >
                {requestSubmitting ? 'Running...' : 'Submit Analysis Request'}
              </Button>
            </>
          }
        >
          <form
            id="request-analysis-form"
            className="analysis-modal-stack"
            onSubmit={handleManualRequestAnalysis}
          >
            <SelectInput
              label="Uploaded Evidence"
              value={requestEvidenceId}
              onChange={(event) => setRequestEvidenceId(event.target.value)}
            >
              {evidences.map((ev) => (
                <option key={ev.id} value={ev.id}>
                  #{ev.id} · {ev.original_filename} (
                  {activityMap[ev.activity_id]?.name || `Activity #${ev.activity_id}`})
                </option>
              ))}
            </SelectInput>

            <label className="analysis-checkbox">
              <input
                type="checkbox"
                checked={requestExecuteNow}
                onChange={(event) => setRequestExecuteNow(event.target.checked)}
              />
              <span>Execute configured vision provider immediately (`execute=true`)</span>
            </label>

            {requestError && (
              <div className="analysis-alert analysis-alert--error" role="alert">
                {requestError}
              </div>
            )}
          </form>
        </Modal>
      )}
    </div>
  );
}
