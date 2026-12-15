import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  evaluateActivityDelay,
  evaluateProjectDelays,
  fetchActivityProgressHistory,
  fetchProjectActivities,
  fetchProjectDelayAssessments,
  fetchProjectEvidence,
  fetchProjectsForUser,
} from '../../services/apiClient';
import {
  EvidenceInspectModal,
  formatLabel,
  formatPct,
  formatTimestamp,
} from '../analysis/AnalysisDetailModals';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { SelectInput, TextInput } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import { DelayDetailModal, delayStatusTone } from './DelayDetailModal';
import './DelaysWorkspace.css';

export function DelaysWorkspace() {
  const { user, isAuthenticated } = useAuthSession();
  const isManager = user?.role === 'project_manager';

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [filterActivityId, setFilterActivityId] = useState('');
  const [filterStatus, setFilterStatus] = useState('');

  const [activities, setActivities] = useState([]);
  const [assessments, setAssessments] = useState([]);
  const [evidences, setEvidences] = useState([]);
  const [latestProgressByActivity, setLatestProgressByActivity] = useState({});

  const [loadingProjects, setLoadingProjects] = useState(false);
  const [loadingData, setLoadingData] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Manager-only evaluation modal
  const [evalModalOpen, setEvalModalOpen] = useState(false);
  const [evalDate, setEvalDate] = useState('');
  const [evaluating, setEvaluating] = useState(false);
  const [evalError, setEvalError] = useState('');
  const [evaluatingActivityId, setEvaluatingActivityId] = useState(null);

  // Inspection modals
  const [detailAssessment, setDetailAssessment] = useState(null);
  const [inspectEvidenceId, setInspectEvidenceId] = useState(null);

  const selectedProject = useMemo(
    () => projects.find((p) => String(p.id) === String(selectedProjectId)) || null,
    [projects, selectedProjectId]
  );

  const isOwnerManager = Boolean(
    isManager &&
      selectedProject &&
      Number(selectedProject.created_by_id) === Number(user?.id)
  );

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
      setError(err.message || 'Unable to load projects.');
    } finally {
      setLoadingProjects(false);
    }
  }, [isAuthenticated, user?.role]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const loadDelays = useCallback(async () => {
    if (!isAuthenticated || !selectedProjectId) {
      setActivities([]);
      setAssessments([]);
      setEvidences([]);
      setLatestProgressByActivity({});
      return;
    }

    setLoadingData(true);
    setError('');
    try {
      const [actList, delayList, evList] = await Promise.all([
        fetchProjectActivities(selectedProjectId),
        fetchProjectDelayAssessments(selectedProjectId, {
          activityId: filterActivityId || undefined,
          status: filterStatus || undefined,
        }),
        fetchProjectEvidence(selectedProjectId),
      ]);

      const nextActs = Array.isArray(actList) ? actList : [];
      const nextDelays = Array.isArray(delayList) ? delayList : [];
      const nextEvs = Array.isArray(evList) ? evList : [];

      setActivities(nextActs);
      setAssessments(nextDelays);
      setEvidences(nextEvs);

      if (nextActs.length > 0) {
        const progressEntries = await Promise.all(
          nextActs.map(async (act) => {
            try {
              const history = await fetchActivityProgressHistory(
                selectedProjectId,
                act.id
              );
              const rows = Array.isArray(history) ? history : [];
              const manual = rows.filter(
                (r) => r.source === 'manual_confirmation'
              );
              const ai = rows.filter((r) => r.source === 'ai_estimate');
              const authoritative =
                manual.length > 0
                  ? manual[manual.length - 1]
                  : ai.length > 0
                    ? ai[ai.length - 1]
                    : null;
              return [act.id, authoritative];
            } catch {
              return [act.id, null];
            }
          })
        );
        setLatestProgressByActivity(Object.fromEntries(progressEntries));
      } else {
        setLatestProgressByActivity({});
      }
    } catch (err) {
      setError(err.message || 'Unable to load project delay assessments.');
    } finally {
      setLoadingData(false);
    }
  }, [isAuthenticated, selectedProjectId, filterActivityId, filterStatus]);

  useEffect(() => {
    loadDelays();
  }, [loadDelays]);

  const activityMap = useMemo(() => {
    const map = {};
    activities.forEach((a) => {
      map[a.id] = a;
    });
    return map;
  }, [activities]);

  // Latest deterministic assessment per activity for project-level summary
  const latestPerActivityMap = useMemo(() => {
    const map = {};
    const chronological = [...assessments].sort((a, b) => {
      const tA = new Date(a.assessed_at || 0).getTime();
      const tB = new Date(b.assessed_at || 0).getTime();
      if (tA !== tB) return tA - tB;
      return (a.id || 0) - (b.id || 0);
    });
    chronological.forEach((item) => {
      map[item.activity_id] = item;
    });
    return map;
  }, [assessments]);

  const projectSummary = useMemo(() => {
    const latestList = Object.values(latestPerActivityMap);
    const delayed = latestList.filter((a) => a.status === 'delayed').length;
    const atRisk = latestList.filter((a) => a.status === 'at_risk').length;
    const onTrack = latestList.filter((a) => a.status === 'on_track').length;
    const notDue = latestList.filter((a) => a.status === 'not_yet_due').length;
    const maxVarianceDays =
      latestList.length > 0
        ? Math.max(...latestList.map((a) => Number(a.variance_days || 0)))
        : null;

    return {
      assessedActivities: latestList.length,
      delayed,
      atRisk,
      onTrack,
      notDue,
      maxVarianceDays,
    };
  }, [latestPerActivityMap]);

  // Show newest assessments first for scannability
  const orderedAssessments = useMemo(() => {
    return [...assessments].sort((a, b) => {
      const tA = new Date(a.assessed_at || 0).getTime();
      const tB = new Date(b.assessed_at || 0).getTime();
      if (tB !== tA) return tB - tA;
      return (b.id || 0) - (a.id || 0);
    });
  }, [assessments]);

  async function handleEvaluateProject(event) {
    event.preventDefault();
    setEvalError('');
    setEvaluating(true);
    try {
      const evaluated = await evaluateProjectDelays(
        selectedProjectId,
        evalDate || null
      );
      setEvalModalOpen(false);
      setNotice(
        `Evaluated deterministic delays across ${
          Array.isArray(evaluated) ? evaluated.length : 0
        } activities.`
      );
      await loadDelays();
    } catch (err) {
      setEvalError(err.message || 'Unable to evaluate project delays.');
    } finally {
      setEvaluating(false);
    }
  }

  async function handleEvaluateSingleActivity(activityId) {
    setEvaluatingActivityId(activityId);
    setError('');
    try {
      const assessed = await evaluateActivityDelay(selectedProjectId, activityId);
      setNotice(
        `Updated assessment for "${
          activityMap[activityId]?.name || `Activity #${activityId}`
        }": ${formatLabel(assessed.status)} (${assessed.variance_days}d variance).`
      );
      await loadDelays();
    } catch (err) {
      setError(err.message || 'Could not evaluate activity delay.');
    } finally {
      setEvaluatingActivityId(null);
    }
  }

  if (!isAuthenticated) {
    return (
      <Panel>
        <PanelHeader
          title="Delay Monitoring & Analysis"
          subtitle="Sign in to inspect deterministic schedule variance assessments and grounded RAG/LLM explanations."
          actions={<Badge tone="blueprint">Auth Required</Badge>}
        />
        <PanelBody>
          <div className="delays-auth-gate">
            <p className="delays-empty">
              Your session is signed out. Sign in with a Project Manager or Site Engineer account
              to inspect project delay assessments.
            </p>
            <div className="delays-auth-actions">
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
    <div className="delays-workspace">
      {/* 1. Project Delay Overview & Filters */}
      <Panel>
        <PanelHeader
          title="Delay Monitoring & Analysis"
          subtitle="Rule-based schedule variance is authoritative; RAG/LLM explanations provide diagnostic context."
          actions={
            <div className="delays-header-actions">
              <Badge tone="blueprint">
                {isManager ? 'Project Manager' : 'Site Engineer'}
              </Badge>
              {isOwnerManager && selectedProjectId && (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => {
                    setEvalError('');
                    setEvalModalOpen(true);
                  }}
                >
                  Evaluate Delays
                </Button>
              )}
            </div>
          }
        />

        <PanelBody>
          {notice && (
            <div className="delays-alert delays-alert--ok" role="status">
              <span>{notice}</span>
            </div>
          )}

          {error && (
            <div className="delays-alert delays-alert--error" role="alert">
              <span>{error}</span>
              <Button variant="secondary" size="sm" onClick={loadDelays}>
                Retry
              </Button>
            </div>
          )}

          <div className="delays-filters">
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
              label="Activity"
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

            <SelectInput
              label="Delay Status"
              value={filterStatus}
              onChange={(event) => setFilterStatus(event.target.value)}
            >
              <option value="">All Statuses</option>
              <option value="delayed">Delayed</option>
              <option value="at_risk">At Risk</option>
              <option value="on_track">On Track</option>
              <option value="not_yet_due">Not Yet Due</option>
            </SelectInput>
          </div>

          {/* Compact 2-col project-level delay metrics */}
          <div className="delays-summary-grid">
            <div className="delays-stat delays-stat--delayed">
              <span className="delays-kv__label">Delayed</span>
              <strong className="delays-stat__val mono">{projectSummary.delayed}</strong>
            </div>
            <div className="delays-stat delays-stat--at_risk">
              <span className="delays-kv__label">At Risk</span>
              <strong className="delays-stat__val mono">{projectSummary.atRisk}</strong>
            </div>
            <div className="delays-stat">
              <span className="delays-kv__label">On Track / Not Due</span>
              <strong className="delays-stat__val mono">
                {projectSummary.onTrack} / {projectSummary.notDue}
              </strong>
            </div>
            <div className="delays-stat">
              <span className="delays-kv__label">Max Delay Variance</span>
              <strong className="delays-stat__val mono">
                {projectSummary.maxVarianceDays !== null
                  ? `${projectSummary.maxVarianceDays} d`
                  : '—'}
              </strong>
            </div>
          </div>
        </PanelBody>
      </Panel>

      {/* 2. Activity-Level Delay Assessments */}
      <Panel>
        <PanelHeader
          title="Activity Delay Assessments"
          subtitle="Click any assessment to inspect deterministic metrics separately from RAG/LLM explanations."
          actions={<Badge tone="neutral">{orderedAssessments.length} Records</Badge>}
        />

        <PanelBody>
          {loadingData ? (
            <p className="delays-empty">Loading project delay assessments...</p>
          ) : orderedAssessments.length === 0 ? (
            <div className="delays-empty-wrap">
              <p className="delays-empty">
                {selectedProjectId
                  ? 'No delay assessments recorded for the selected project or filter yet.'
                  : 'Select a project to view delay assessments.'}
              </p>
              {isOwnerManager && activities.length > 0 && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setEvalModalOpen(true)}
                >
                  Run Project Delay Evaluation
                </Button>
              )}
            </div>
          ) : (
            <div className="delays-list">
              {orderedAssessments.map((item) => {
                const act = activityMap[item.activity_id];
                const actEvidences = evidences.filter(
                  (ev) => ev.activity_id === item.activity_id
                );
                const latestProg = latestProgressByActivity[item.activity_id] || null;
                const hasNumbers =
                  item.expected_progress !== null &&
                  item.expected_progress !== undefined;

                return (
                  <article
                    key={item.id}
                    className={`delay-card delay-card--${item.status}`}
                  >
                    <div className="delay-card__top">
                      <div>
                        <strong className="delay-card__title">
                          {act?.name || `Activity #${item.activity_id}`}
                        </strong>
                        <span className="delay-card__sub mono">
                          {act
                            ? `${act.planned_start_date} -> ${act.planned_end_date}`
                            : 'Schedule unavailable'}{' '}
                          · Assessed {formatTimestamp(item.assessed_at)}
                        </span>
                      </div>
                      <Badge tone={delayStatusTone(item.status)}>
                        {formatLabel(item.status)}
                      </Badge>
                    </div>

                    <div className="delays-two-col">
                      <div className="delays-kv">
                        <span className="delays-kv__label">Estimated Delay</span>
                        <strong className="delays-kv__val mono">
                          {item.variance_days} days
                        </strong>
                      </div>
                      <div className="delays-kv">
                        <span className="delays-kv__label">
                          {hasNumbers ? 'Expected / Actual' : 'Authoritative Progress'}
                        </span>
                        <strong className="delays-kv__val mono">
                          {hasNumbers
                            ? `${formatPct(item.expected_progress)} / ${formatPct(
                                item.actual_progress
                              )}`
                            : latestProg
                              ? `${formatPct(latestProg.progress_percentage)} (${
                                  latestProg.source === 'manual_confirmation'
                                    ? 'Confirmed'
                                    : 'AI Est.'
                                })`
                              : act
                                ? `${formatPct(act.progress)} (Schedule)`
                                : '—'}
                        </strong>
                      </div>
                    </div>

                    {item.explanation && (
                      <p className="delay-card__rule">{item.explanation}</p>
                    )}

                    <div className="delay-card__footer">
                      <span className="delay-card__refs mono">
                        {actEvidences.length} evidence ·{' '}
                        {latestProg
                          ? latestProg.source === 'manual_confirmation'
                            ? 'Manager progress'
                            : 'AI progress'
                          : 'No ProgressRecord'}
                      </span>
                      <div className="delay-card__actions">
                        {isOwnerManager && (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled={evaluatingActivityId === item.activity_id}
                            onClick={() =>
                              handleEvaluateSingleActivity(item.activity_id)
                            }
                          >
                            {evaluatingActivityId === item.activity_id
                              ? 'Evaluating...'
                              : 'Re-evaluate'}
                          </Button>
                        )}
                        <Button
                          type="button"
                          variant="primary"
                          size="sm"
                          onClick={() => setDetailAssessment(item)}
                        >
                          Details & Explanation
                        </Button>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* Detail + RAG/LLM Explanation Modal */}
      <DelayDetailModal
        open={Boolean(detailAssessment)}
        onClose={() => setDetailAssessment(null)}
        projectId={selectedProjectId}
        assessment={detailAssessment}
        activity={detailAssessment ? activityMap[detailAssessment.activity_id] : null}
        activityEvidences={
          detailAssessment
            ? evidences.filter(
                (ev) => ev.activity_id === detailAssessment.activity_id
              )
            : []
        }
        latestProgressRecord={
          detailAssessment
            ? latestProgressByActivity[detailAssessment.activity_id] || null
            : null
        }
        isOwnerManager={isOwnerManager}
        onInspectEvidence={(evId) => setInspectEvidenceId(evId)}
      />

      <EvidenceInspectModal
        open={Boolean(inspectEvidenceId)}
        onClose={() => setInspectEvidenceId(null)}
        projectId={selectedProjectId}
        evidenceId={inspectEvidenceId}
      />

      {/* Owner Manager Manual Evaluation Modal */}
      {isOwnerManager && (
        <Modal
          open={evalModalOpen}
          onClose={() => setEvalModalOpen(false)}
          title="Evaluate Project Delays"
          subtitle="Run deterministic rule-based schedule variance across all project activities."
          footer={
            <>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setEvalModalOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                form="evaluate-delays-form"
                variant="primary"
                size="sm"
                disabled={evaluating}
              >
                {evaluating ? 'Evaluating...' : 'Run Evaluation'}
              </Button>
            </>
          }
        >
          <form
            id="evaluate-delays-form"
            className="delay-modal-stack"
            onSubmit={handleEvaluateProject}
          >
            <TextInput
              label="Evaluation Date (Optional)"
              type="date"
              hint="Leave blank to evaluate against today's date."
              value={evalDate}
              onChange={(event) => setEvalDate(event.target.value)}
            />
            {evalError && (
              <div className="delays-alert delays-alert--error" role="alert">
                {evalError}
              </div>
            )}
          </form>
        </Modal>
      )}
    </div>
  );
}
