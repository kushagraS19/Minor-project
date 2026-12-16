import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  fetchDelayExplanation,
  fetchProjectDelayAssessments,
  fetchProjectEvidence,
  fetchProjectMilestones,
  fetchProjectScheduleComparison,
  fetchProjectsForUser,
} from '../../services/apiClient';
import { EvidenceInspectModal, formatLabel } from '../analysis/AnalysisDetailModals';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { ArrowRightIcon, PinIcon } from '../ui/Icons';
import { SelectInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import './ProjectManagerDashboard.css';

function getTone(status) {
  if (status === 'completed' || status === 'on_track' || status === 'approved' || status === 'verified') {
    return 'on_track';
  }
  if (status === 'at_risk' || status === 'extracted') return 'at_risk';
  if (status === 'delayed' || status === 'rejected' || status === 'outside_geofence') return 'delayed';
  return 'blueprint';
}

export function ProjectManagerDashboard() {
  const { user, isAuthenticated } = useAuthSession();
  const isManager = user?.role === 'project_manager';

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [comparison, setComparison] = useState(null);
  const [milestones, setMilestones] = useState([]);
  const [evidences, setEvidences] = useState([]);
  const [assessments, setAssessments] = useState([]);
  const [explanationsByAssessmentId, setExplanationsByAssessmentId] = useState({});

  const [loading, setLoading] = useState(false);
  const [loadingDetails, setLoadingDetails] = useState(false);
  const [error, setError] = useState('');
  const [inspectEvidenceId, setInspectEvidenceId] = useState(null);

  const loadProjects = useCallback(async () => {
    if (!isAuthenticated || !isManager) return;
    setLoading(true);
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
      } else {
        setSelectedProjectId('');
      }
    } catch (err) {
      setError(err.message || 'Unable to load projects.');
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, isManager, user?.role]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const loadProjectTelemetry = useCallback(async () => {
    if (!selectedProjectId || !isAuthenticated || !isManager) {
      setComparison(null);
      setMilestones([]);
      setEvidences([]);
      setAssessments([]);
      setExplanationsByAssessmentId({});
      return;
    }

    setLoadingDetails(true);
    setError('');
    try {
      const [compData, msData, evData, delayData] = await Promise.all([
        fetchProjectScheduleComparison(selectedProjectId),
        fetchProjectMilestones(selectedProjectId),
        fetchProjectEvidence(selectedProjectId),
        fetchProjectDelayAssessments(selectedProjectId),
      ]);
      setComparison(compData || null);
      setMilestones(Array.isArray(msData) ? msData : []);
      setEvidences(Array.isArray(evData) ? evData : []);
      const delayList = Array.isArray(delayData) ? delayData : [];
      setAssessments(delayList);

      // Load existing stored AI delay explanations for latest flagged/delayed assessments
      const targetAssessments = delayList
        .filter((d) => d.status === 'delayed' || d.status === 'at_risk')
        .slice(0, 4);
      const expEntries = await Promise.all(
        targetAssessments.map(async (item) => {
          try {
            const exp = await fetchDelayExplanation(selectedProjectId, item.id);
            return [item.id, exp];
          } catch {
            return [item.id, null];
          }
        })
      );
      setExplanationsByAssessmentId(Object.fromEntries(expEntries));
    } catch (err) {
      setError(err.message || 'Unable to load project schedule and delay overview.');
    } finally {
      setLoadingDetails(false);
    }
  }, [selectedProjectId, isAuthenticated, isManager]);

  useEffect(() => {
    loadProjectTelemetry();
  }, [loadProjectTelemetry]);

  const selectedProject = useMemo(
    () => projects.find((p) => String(p.id) === String(selectedProjectId)) || null,
    [projects, selectedProjectId]
  );

  const delayedActivities = useMemo(
    () =>
      (comparison?.activities || []).filter(
        (act) => act.comparison_status === 'delayed' || act.comparison_status === 'at_risk'
      ),
    [comparison]
  );

  const activityNameById = useMemo(() => {
    const map = {};
    (comparison?.activities || []).forEach((a) => {
      map[a.activity_id] = a.name;
    });
    return map;
  }, [comparison]);

  const latestUpload = comparison?.latest_schedule_upload || null;

  return (
    <div className="pm-dash">
      <div className="pm-dash__intro">
        <div className="pm-dash__role">
          <div className="eyebrow">
            <span className="eyebrow-dot" />
            <span>Project Manager Dashboard</span>
          </div>
          {latestUpload ? (
            <Badge tone={getTone(latestUpload.status)}>
              Schedule: {formatLabel(latestUpload.status)}
            </Badge>
          ) : comparison?.baseline_approved ? (
            <Badge tone="on_track">Baseline Active</Badge>
          ) : (
            <Badge tone="neutral">No Baseline Yet</Badge>
          )}
        </div>
        <div className="pm-dash__intro-links">
          <Link
            to={selectedProject ? `/app/schedule?projectId=${selectedProject.id}` : '/app/schedule'}
            className="pm-dash__action-link mono"
          >
            <span>Schedule Management</span>
            <ArrowRightIcon size={13} />
          </Link>
          <Link to="/app/projects" className="pm-dash__action-link mono">
            <span>Manage Projects</span>
            <ArrowRightIcon size={13} />
          </Link>
        </div>
      </div>

      {error && (
        <div className="projects-banner projects-banner--error" role="alert">
          <span>{error}</span>
          <Button variant="secondary" size="sm" onClick={loadProjectTelemetry}>
            Retry
          </Button>
        </div>
      )}

      {loading ? (
        <Panel>
          <PanelBody>
            <p className="projects-empty">Loading managed projects...</p>
          </PanelBody>
        </Panel>
      ) : projects.length === 0 ? (
        <Panel>
          <PanelBody>
            <p className="projects-empty">
              No projects created yet. Create a project and upload a schedule to begin tracking planned vs actual progress.
            </p>
            <Link to="/app/projects">
              <Button variant="primary" size="sm">
                Create First Project
              </Button>
            </Link>
          </PanelBody>
        </Panel>
      ) : (
        <>
          <Panel>
            <PanelBody>
              <SelectInput
                label="Active Project"
                value={selectedProjectId}
                onChange={(event) => setSelectedProjectId(event.target.value)}
              >
                {projects.map((proj) => (
                  <option key={proj.id} value={String(proj.id)}>
                    {proj.name} ({proj.planned_start_date} to {proj.planned_end_date})
                  </option>
                ))}
              </SelectInput>
            </PanelBody>
          </Panel>

          {/* 1. Summary Metrics (2-column compact grid on mobile) */}
          <section aria-label="Project summary metrics" className="pm-dash__metrics">
            <article className="panel pm-metric-card">
              <div className="pm-metric-card__top">
                <span className="pm-metric-card__label mono">Total Projects</span>
                <span className="pm-metric-dot pm-metric-dot--blueprint" aria-hidden="true" />
              </div>
              <div className="pm-metric-card__bottom">
                <strong className="pm-metric-card__value tabular">{projects.length}</strong>
                <span className="pm-metric-card__meta mono">Owned</span>
              </div>
            </article>

            <article className="panel pm-metric-card">
              <div className="pm-metric-card__top">
                <span className="pm-metric-card__label mono">Actual vs Plan</span>
                <span className="pm-metric-dot pm-metric-dot--on_track" aria-hidden="true" />
              </div>
              <div className="pm-metric-card__bottom">
                <strong className="pm-metric-card__value tabular">
                  {comparison ? `${Math.round(comparison.overall_actual_progress)}%` : '—'}
                </strong>
                <span className="pm-metric-card__meta mono">
                  {comparison ? `vs ${Math.round(comparison.overall_planned_progress)}% plan` : '—'}
                </span>
              </div>
            </article>

            <article className="panel pm-metric-card">
              <div className="pm-metric-card__top">
                <span className="pm-metric-card__label mono">At Risk</span>
                <span className="pm-metric-dot pm-metric-dot--at_risk" aria-hidden="true" />
              </div>
              <div className="pm-metric-card__bottom">
                <strong className="pm-metric-card__value tabular">
                  {comparison ? comparison.at_risk_activities : 0}
                </strong>
                <span className="pm-metric-card__meta mono">Activities</span>
              </div>
            </article>

            <article className="panel pm-metric-card">
              <div className="pm-metric-card__top">
                <span className="pm-metric-card__label mono">Delayed</span>
                <span className="pm-metric-dot pm-metric-dot--delayed" aria-hidden="true" />
              </div>
              <div className="pm-metric-card__bottom">
                <strong className="pm-metric-card__value tabular">
                  {comparison ? comparison.delayed_activities : 0}
                </strong>
                <span className="pm-metric-card__meta mono">
                  {comparison ? `Max ${comparison.max_delay_days}d` : '0d'}
                </span>
              </div>
            </article>
          </section>

          <div className="pm-dash__split">
            {/* 2. Uploaded Schedule & Planned vs Actual Timeline */}
            <Panel>
              <PanelHeader
                title="Schedule & Planned vs Actual"
                subtitle={
                  latestUpload
                    ? `File: ${latestUpload.original_filename} (${formatLabel(latestUpload.status)})`
                    : 'Submitted project activities and schedule variance'
                }
                actions={
                  <Link
                    to={selectedProject ? `/app/schedule?projectId=${selectedProject.id}` : '/app/schedule'}
                    className="pm-panel-link mono"
                  >
                    <span>Manage</span>
                    <ArrowRightIcon size={12} />
                  </Link>
                }
              />
              {loadingDetails ? (
                <PanelBody>
                  <p className="projects-empty">Loading schedule comparison...</p>
                </PanelBody>
              ) : !comparison || comparison.activities.length === 0 ? (
                <PanelBody>
                  <p className="projects-empty">
                    No approved schedule activities yet. Upload a PDF, Excel, or CSV schedule in Schedule Management.
                  </p>
                </PanelBody>
              ) : (
                <div className="pm-list">
                  {comparison.activities.map((act) => (
                    <Link
                      key={act.activity_id}
                      to={`/app/projects/${selectedProject.id}#schedule`}
                      className="pm-project-row"
                    >
                      <div className="pm-project-row__head">
                        <span className="pm-project-row__name">{act.name}</span>
                        <Badge tone={getTone(act.comparison_status)}>
                          {formatLabel(act.comparison_status)}
                          {act.variance_days > 0 ? ` · +${act.variance_days}d` : ''}
                        </Badge>
                      </div>
                      <div className="pm-project-row__meta mono">
                        <span>
                          {act.planned_start_date} &rarr; {act.planned_end_date} ({act.duration_days}d)
                        </span>
                        <span>Plan {Math.round(act.expected_progress)}%</span>
                      </div>
                      <div className="pm-project-row__progress">
                        <div className="pm-progress-track" aria-hidden="true">
                          <div
                            className={`pm-progress-fill pm-progress-fill--${getTone(act.comparison_status)}`}
                            style={{ width: `${Math.min(100, Math.max(0, act.actual_progress))}%` }}
                          />
                        </div>
                        <strong className="pm-project-row__pct mono tabular">
                          {Math.round(act.actual_progress)}%
                        </strong>
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </Panel>

            {/* 3. Delayed Activities & AI Explanations */}
            <Panel>
              <PanelHeader
                title="Delay Alerts & AI Explanations"
                subtitle="Calculated delays paired with stored RAG delay explanations."
                actions={
                  <Link to="/app/delays" className="pm-panel-link mono">
                    <span>Open Delays</span>
                    <ArrowRightIcon size={12} />
                  </Link>
                }
              />
              {loadingDetails ? (
                <PanelBody>
                  <p className="projects-empty">Loading delay diagnostics...</p>
                </PanelBody>
              ) : delayedActivities.length === 0 && assessments.length === 0 ? (
                <PanelBody>
                  <p className="projects-empty">No delayed or at-risk activities detected.</p>
                </PanelBody>
              ) : (
                <div className="pm-list">
                  {(assessments.length > 0 ? assessments.slice(0, 5) : delayedActivities).map((item) => {
                    const isAssessment = 'assessed_at' in item;
                    const actId = item.activity_id;
                    const statusVal = isAssessment ? item.status : item.comparison_status;
                    const exp = isAssessment ? explanationsByAssessmentId[item.id] : null;
                    return (
                      <div key={isAssessment ? `da-${item.id}` : `cmp-${actId}`} className="pm-delay-row">
                        <div className="pm-delay-row__head">
                          <span className="pm-delay-row__title">
                            {activityNameById[actId] || `Activity #${actId}`}
                          </span>
                          <Badge tone={getTone(statusVal)}>
                            {formatLabel(statusVal)} · +{item.variance_days}d
                          </Badge>
                        </div>
                        <p className="pm-delay-row__meta">
                          {exp?.summary_explanation || item.explanation}
                        </p>
                      </div>
                    );
                  })}
                </div>
              )}
            </Panel>
          </div>

          <div className="pm-dash__split">
            {/* 4. Milestones */}
            <Panel>
              <PanelHeader
                title="Project Milestones"
                subtitle="Target checkpoints from approved schedule."
                actions={
                  <Link
                    to={selectedProject ? `/app/schedule?projectId=${selectedProject.id}` : '/app/schedule'}
                    className="pm-panel-link mono"
                  >
                    <span>Schedule</span>
                    <ArrowRightIcon size={12} />
                  </Link>
                }
              />
              {milestones.length === 0 ? (
                <PanelBody>
                  <p className="projects-empty">No milestones defined for this project.</p>
                </PanelBody>
              ) : (
                <div className="pm-list">
                  {milestones.slice(0, 6).map((ms) => (
                    <div key={ms.id} className="pm-milestone-row">
                      <div className="pm-milestone-row__main">
                        <span className="pm-milestone-row__name">{ms.name}</span>
                        <span className="pm-milestone-row__project mono">
                          Due {ms.planned_date}
                          {ms.actual_date ? ` · Actual ${ms.actual_date}` : ''}
                        </span>
                      </div>
                      <Badge tone={getTone(ms.status)}>{formatLabel(ms.status)}</Badge>
                    </div>
                  ))}
                </div>
              )}
            </Panel>

            {/* 5. Supporting Evidence */}
            <Panel>
              <PanelHeader
                title="Supporting Site Evidence"
                subtitle="Submitted media linked to scheduled activities."
                actions={
                  <Link to="/app/evidence" className="pm-panel-link mono">
                    <span>Gallery</span>
                    <ArrowRightIcon size={12} />
                  </Link>
                }
              />
              {evidences.length === 0 ? (
                <PanelBody>
                  <p className="projects-empty">No evidence submissions uploaded for this project yet.</p>
                </PanelBody>
              ) : (
                <div className="pm-list">
                  {evidences.slice(0, 5).map((ev) => (
                    <button
                      key={ev.id}
                      type="button"
                      className="pm-activity-row pm-evidence-btn"
                      onClick={() => setInspectEvidenceId(ev.id)}
                    >
                      <div className="pm-delay-row__head">
                        <span className="pm-activity-row__text">{ev.original_filename}</span>
                        <Badge tone={getTone(ev.location_verification_status)}>
                          <PinIcon size={10} />
                          <span>{formatLabel(ev.location_verification_status)}</span>
                        </Badge>
                      </div>
                      <span className="pm-activity-row__meta mono">
                        {activityNameById[ev.activity_id] || `Activity #${ev.activity_id}`} · Review:{' '}
                        {formatLabel(ev.review_status || 'pending')}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </Panel>
          </div>
        </>
      )}

      <EvidenceInspectModal
        open={Boolean(inspectEvidenceId)}
        onClose={() => setInspectEvidenceId(null)}
        projectId={selectedProjectId}
        evidenceId={inspectEvidenceId}
      />
    </div>
  );
}
