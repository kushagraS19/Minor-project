import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  fetchActivityProgressHistory,
  fetchProjectActivities,
  fetchProjectAnalysisResults,
  fetchProjectDelayAssessments,
  fetchProjectEvidence,
  fetchProjectMilestones,
  fetchProjectsForUser,
} from '../../services/apiClient';
import {
  AnalysisResultDetailModal,
  EvidenceInspectModal,
  formatLabel,
  formatPct,
  formatRatioPct,
  formatTimestamp,
} from '../analysis/AnalysisDetailModals';
import { DelayDetailModal, delayStatusTone } from '../delays/DelayDetailModal';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { SelectInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import './ReportsWorkspace.css';

function getTodayIsoDate() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function ReportsWorkspace() {
  const { user, isAuthenticated } = useAuthSession();
  const isManager = user?.role === 'project_manager';

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [filterActivityId, setFilterActivityId] = useState('');

  const [activities, setActivities] = useState([]);
  const [milestones, setMilestones] = useState([]);
  const [evidences, setEvidences] = useState([]);
  const [results, setResults] = useState([]);
  const [assessments, setAssessments] = useState([]);
  const [historyByActivity, setHistoryByActivity] = useState({});

  const [loadingProjects, setLoadingProjects] = useState(false);
  const [loadingReport, setLoadingReport] = useState(false);
  const [error, setError] = useState('');

  // Reusable inspection modals
  const [inspectEvidenceId, setInspectEvidenceId] = useState(null);
  const [inspectResult, setInspectResult] = useState(null);
  const [inspectDelay, setInspectDelay] = useState(null);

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

  const loadReportData = useCallback(async () => {
    if (!isAuthenticated || !selectedProjectId) {
      setActivities([]);
      setMilestones([]);
      setEvidences([]);
      setResults([]);
      setAssessments([]);
      setHistoryByActivity({});
      return;
    }

    setLoadingReport(true);
    setError('');
    try {
      const [actList, msList, evList, resList, delayList] = await Promise.all([
        fetchProjectActivities(selectedProjectId),
        fetchProjectMilestones(selectedProjectId),
        fetchProjectEvidence(selectedProjectId),
        fetchProjectAnalysisResults(selectedProjectId),
        fetchProjectDelayAssessments(selectedProjectId),
      ]);

      const nextActs = Array.isArray(actList) ? actList : [];
      setActivities(nextActs);
      setMilestones(Array.isArray(msList) ? msList : []);
      setEvidences(Array.isArray(evList) ? evList : []);
      setResults(Array.isArray(resList) ? resList : []);
      setAssessments(Array.isArray(delayList) ? delayList : []);

      if (nextActs.length > 0) {
        const entries = await Promise.all(
          nextActs.map(async (act) => {
            try {
              const rows = await fetchActivityProgressHistory(
                selectedProjectId,
                act.id
              );
              return [act.id, Array.isArray(rows) ? rows : []];
            } catch {
              return [act.id, []];
            }
          })
        );
        setHistoryByActivity(Object.fromEntries(entries));
      } else {
        setHistoryByActivity({});
      }
    } catch (err) {
      setError(err.message || 'Unable to load consolidated project insights.');
    } finally {
      setLoadingReport(false);
    }
  }, [isAuthenticated, selectedProjectId]);

  useEffect(() => {
    loadReportData();
  }, [loadReportData]);

  const activityInsights = useMemo(() => {
    const todayIso = getTodayIsoDate();
    const sortedActs = [...activities].sort((a, b) =>
      (a.planned_start_date || '').localeCompare(b.planned_start_date || '')
    );

    const latestDelayByAct = {};
    [...assessments]
      .sort((a, b) => {
        const tA = new Date(a.assessed_at || 0).getTime();
        const tB = new Date(b.assessed_at || 0).getTime();
        return tA !== tB ? tA - tB : (a.id || 0) - (b.id || 0);
      })
      .forEach((d) => {
        latestDelayByAct[d.activity_id] = d;
      });

    const latestResultByAct = {};
    [...results]
      .sort((a, b) => (a.id || 0) - (b.id || 0))
      .forEach((r) => {
        if (r.activity_id) latestResultByAct[r.activity_id] = r;
      });

    return sortedActs.map((act) => {
      const history = historyByActivity[act.id] || [];
      const manuals = history.filter((r) => r.source === 'manual_confirmation');
      const ais = history.filter((r) => r.source === 'ai_estimate');
      const approvedAis = ais.filter(
        (r) => r.approval_status === 'approved' || r.approval_status === 'corrected'
      );
      const latestManual = manuals.length > 0 ? manuals[manuals.length - 1] : null;
      const latestAi = ais.length > 0 ? ais[ais.length - 1] : null;
      const latestApprovedAi =
        approvedAis.length > 0 ? approvedAis[approvedAis.length - 1] : null;

      let authoritativePct = Number(act.progress || 0);
      let authoritySource = 'schedule';
      if (latestManual) {
        authoritativePct = Number(latestManual.progress_percentage);
        authoritySource = 'manual_confirmation';
      } else if (latestApprovedAi) {
        authoritativePct = Number(
          latestApprovedAi.approved_progress_percentage ??
            latestApprovedAi.progress_percentage
        );
        authoritySource = 'ai_estimate';
      }

      const actEvidences = evidences.filter((ev) => ev.activity_id === act.id);
      const isCompleted = act.status === 'completed' || authoritativePct >= 100;
      const isOverdue = !isCompleted && act.planned_end_date < todayIso;

      return {
        activity: act,
        latestManual,
        latestAi,
        authoritativePct,
        authoritySource,
        latestDelay: latestDelayByAct[act.id] || null,
        latestResult: latestResultByAct[act.id] || null,
        evidences: actEvidences,
        isCompleted,
        isOverdue,
      };
    });
  }, [activities, assessments, results, historyByActivity, evidences]);

  const visibleInsights = useMemo(() => {
    if (!filterActivityId) return activityInsights;
    return activityInsights.filter(
      (item) => String(item.activity.id) === String(filterActivityId)
    );
  }, [activityInsights, filterActivityId]);

  const reportSummary = useMemo(() => {
    const totalActs = activityInsights.length;
    const confirmedActs = activityInsights.filter((i) => Boolean(i.latestManual)).length;
    const aiEstimatedActs = activityInsights.filter((i) => Boolean(i.latestAi)).length;
    const overdueActs = activityInsights.filter((i) => i.isOverdue).length;
    const completedActs = activityInsights.filter((i) => i.isCompleted).length;

    const avgProgress =
      totalActs > 0
        ? activityInsights.reduce((acc, i) => acc + i.authoritativePct, 0) / totalActs
        : null;

    const assessedDelays = activityInsights
      .map((i) => i.latestDelay)
      .filter(Boolean);
    const delayedCount = assessedDelays.filter((d) => d.status === 'delayed').length;
    const atRiskCount = assessedDelays.filter((d) => d.status === 'at_risk').length;
    const maxVariance =
      assessedDelays.length > 0
        ? Math.max(...assessedDelays.map((d) => Number(d.variance_days || 0)))
        : null;

    const completedMilestones = milestones.filter(
      (ms) => ms.status === 'completed' || Boolean(ms.actual_date)
    ).length;
    const verifiedEvidenceCount = evidences.filter(
      (ev) => ev.location_verification_status === 'verified'
    ).length;

    return {
      totalActs,
      confirmedActs,
      aiEstimatedActs,
      overdueActs,
      completedActs,
      avgProgress,
      delayedCount,
      atRiskCount,
      maxVariance,
      completedMilestones,
      totalMilestones: milestones.length,
      verifiedEvidenceCount,
      totalResults: results.length,
    };
  }, [activityInsights, milestones, evidences, results]);

  if (!isAuthenticated) {
    return (
      <Panel>
        <PanelHeader
          title="Reports & Project Insights"
          subtitle="Sign in to view consolidated schedule performance, evidence-backed activity progress, and delay insights."
          actions={<Badge tone="blueprint">Auth Required</Badge>}
        />
        <PanelBody>
          <div className="reports-auth-gate">
            <p className="reports-empty">
              Your session is signed out. Sign in with a Project Manager or Site Engineer
              account to view project insights.
            </p>
            <div className="reports-auth-actions">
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
    <div className="reports-workspace">
      {/* 1. Project & Activity Filter + Consolidated Executive KPIs */}
      <Panel>
        <PanelHeader
          title="Reports & Project Insights"
          subtitle="Consolidated schedule, evidence, progress authority, and deterministic delay summary."
          actions={
            <Badge tone="blueprint">
              {isManager ? 'Project Manager' : 'Site Engineer'}
            </Badge>
          }
        />
        <PanelBody>
          {error && (
            <div className="reports-alert reports-alert--error" role="alert">
              <span>{error}</span>
              <Button variant="secondary" size="sm" onClick={loadReportData}>
                Retry
              </Button>
            </div>
          )}

          <div className="reports-filters">
            <SelectInput
              label="Project"
              value={selectedProjectId}
              disabled={loadingProjects || projects.length === 0}
              onChange={(event) => {
                setSelectedProjectId(event.target.value);
                setFilterActivityId('');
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
              label="Activity Scope"
              value={filterActivityId}
              disabled={activities.length === 0}
              onChange={(event) => setFilterActivityId(event.target.value)}
            >
              <option value="">All Activities ({activities.length})</option>
              {activities.map((act) => (
                <option key={act.id} value={act.id}>
                  {act.name}
                </option>
              ))}
            </SelectInput>
          </div>

          <div className="reports-summary-grid">
            <div className="reports-stat">
              <span className="reports-kv__label">Authoritative Progress</span>
              <strong className="reports-stat__val mono">
                {reportSummary.avgProgress !== null
                  ? formatPct(reportSummary.avgProgress)
                  : '—'}
              </strong>
              <span className="reports-kv__meta">
                {reportSummary.confirmedActs} confirmed · {reportSummary.aiEstimatedActs} AI
              </span>
            </div>

            <div className="reports-stat">
              <span className="reports-kv__label">Schedule & Milestones</span>
              <strong className="reports-stat__val mono">
                {reportSummary.completedActs}/{reportSummary.totalActs} acts
              </strong>
              <span className="reports-kv__meta">
                {reportSummary.overdueActs} overdue · {reportSummary.completedMilestones}/
                {reportSummary.totalMilestones} ms
              </span>
            </div>

            <div
              className={`reports-stat ${
                reportSummary.delayedCount > 0 ? 'reports-stat--delayed' : ''
              }`}
            >
              <span className="reports-kv__label">Delay Insights</span>
              <strong className="reports-stat__val mono">
                {reportSummary.delayedCount} delayed · {reportSummary.atRiskCount} risk
              </strong>
              <span className="reports-kv__meta">
                Max variance:{' '}
                {reportSummary.maxVariance !== null
                  ? `${reportSummary.maxVariance} d`
                  : '—'}
              </span>
            </div>

            <div className="reports-stat">
              <span className="reports-kv__label">Evidence & Vision</span>
              <strong className="reports-stat__val mono">
                {reportSummary.verifiedEvidenceCount} verified
              </strong>
              <span className="reports-kv__meta">
                {reportSummary.totalResults} analysis results
              </span>
            </div>
          </div>
        </PanelBody>
      </Panel>

      {/* 2. Evidence-Backed Activity Summaries */}
      <Panel>
        <PanelHeader
          title="Evidence-Backed Activity Insights"
          subtitle="Distinguishes authoritative manager confirmations from advisory AI estimates and deterministic delays."
          actions={<Badge tone="neutral">{visibleInsights.length} Activities</Badge>}
        />
        <PanelBody>
          {loadingReport ? (
            <p className="reports-empty">Loading project insights...</p>
          ) : visibleInsights.length === 0 ? (
            <p className="reports-empty">
              {selectedProjectId
                ? 'No project activities available to summarize yet.'
                : 'Select a project to inspect consolidated insights.'}
            </p>
          ) : (
            <div className="reports-list">
              {visibleInsights.map((row) => {
                const {
                  activity,
                  latestManual,
                  latestAi,
                  authoritativePct,
                  authoritySource,
                  latestDelay,
                  latestResult,
                  evidences: actEvidences,
                  isOverdue,
                } = row;
                const agg = latestResult?.progress_aggregation || null;
                const vision = latestResult?.result || null;
                const latestEvidence =
                  actEvidences.length > 0
                    ? actEvidences[actEvidences.length - 1]
                    : null;

                return (
                  <article key={activity.id} className="report-card">
                    <div className="report-card__top">
                      <div>
                        <strong className="report-card__title">{activity.name}</strong>
                        <span className="report-card__sub mono">
                          {activity.planned_start_date} &rarr; {activity.planned_end_date} ·{' '}
                          {formatLabel(activity.status)}
                        </span>
                      </div>
                      <div className="reports-badges">
                        {isOverdue && <Badge tone="delayed">Overdue</Badge>}
                        {latestDelay ? (
                          <Badge tone={delayStatusTone(latestDelay.status)}>
                            {formatLabel(latestDelay.status)} ({latestDelay.variance_days}d)
                          </Badge>
                        ) : (
                          <Badge tone="neutral">No Delay Eval</Badge>
                        )}
                      </div>
                    </div>

                    <div className="report-bar-row">
                      <div className="report-track" aria-hidden="true">
                        <div
                          className={`report-fill ${
                            authoritySource === 'manual_confirmation'
                              ? 'report-fill--manual'
                              : 'report-fill--ai'
                          }`}
                          style={{
                            width: `${Math.max(0, Math.min(100, authoritativePct))}%`,
                          }}
                        />
                      </div>
                      <strong className="mono report-bar-pct">
                        {formatPct(authoritativePct)}
                      </strong>
                    </div>

                    <div className="reports-two-col">
                      <div className="reports-kv reports-kv--manual">
                        <span className="reports-kv__label">
                          Manager Confirmed (Authoritative)
                        </span>
                        <strong className="reports-kv__val mono">
                          {latestManual
                            ? formatPct(latestManual.progress_percentage)
                            : 'Not confirmed'}
                        </strong>
                        <span className="reports-kv__meta">
                          {latestManual
                            ? formatTimestamp(latestManual.recorded_at)
                            : 'Awaiting manager sign-off'}
                        </span>
                      </div>

                      <div className="reports-kv reports-kv--ai">
                        <span className="reports-kv__label">
                          AI Estimate (
                          {latestAi
                            ? formatLabel(latestAi.approval_status || 'pending_approval')
                            : 'Advisory'}
                          )
                        </span>
                        <strong className="reports-kv__val mono">
                          {latestAi
                            ? formatPct(latestAi.progress_percentage)
                            : agg?.status === 'insufficient_evidence'
                              ? 'Insufficient evidence'
                              : 'No AI estimate'}
                        </strong>
                        <span className="reports-kv__meta">
                          {latestAi?.approval_status === 'pending_approval'
                            ? 'Pending manager approval — excluded from official progress'
                            : latestAi?.reviewed_at
                              ? `Reviewed ${formatTimestamp(latestAi.reviewed_at)}`
                              : vision
                                ? `${formatLabel(vision.observed_stage)} · Conf. ${formatRatioPct(
                                    vision.overall_confidence
                                  )}`
                                : 'No vision result'}
                        </span>
                      </div>
                    </div>

                    <div className="report-card__footer">
                      <span className="mono reports-kv__meta">
                        {actEvidences.length} verified evidence
                        {latestDelay
                          ? ` · Assessed ${formatTimestamp(latestDelay.assessed_at)}${
                              latestDelay.schedule_version_id
                                ? ` · Baseline #${latestDelay.schedule_version_id}`
                                : ''
                            }`
                          : ''}
                      </span>
                      <div className="reports-actions">
                        {latestEvidence && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setInspectEvidenceId(latestEvidence.id)}
                          >
                            Evidence
                          </Button>
                        )}
                        {latestResult && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setInspectResult(latestResult)}
                          >
                            Analysis
                          </Button>
                        )}
                        {latestDelay && (
                          <Button
                            variant="primary"
                            size="sm"
                            onClick={() => setInspectDelay(latestDelay)}
                          >
                            Delay Insight
                          </Button>
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* Modals */}
      <EvidenceInspectModal
        open={Boolean(inspectEvidenceId)}
        onClose={() => setInspectEvidenceId(null)}
        projectId={selectedProjectId}
        evidenceId={inspectEvidenceId}
      />

      <AnalysisResultDetailModal
        open={Boolean(inspectResult)}
        onClose={() => setInspectResult(null)}
        result={inspectResult}
        activityName={
          inspectResult
            ? activities.find((a) => a.id === inspectResult.activity_id)?.name
            : ''
        }
        progressPair={
          inspectResult
            ? (() => {
                const match = activityInsights.find(
                  (i) => i.activity.id === inspectResult.activity_id
                );
                return match
                  ? {
                      aiEstimate: match.latestAi,
                      manualConfirmation: match.latestManual,
                    }
                  : null;
              })()
            : null
        }
        onInspectEvidence={(evId) => setInspectEvidenceId(evId)}
      />

      <DelayDetailModal
        open={Boolean(inspectDelay)}
        onClose={() => setInspectDelay(null)}
        projectId={selectedProjectId}
        assessment={inspectDelay}
        activity={
          inspectDelay
            ? activities.find((a) => a.id === inspectDelay.activity_id)
            : null
        }
        activityEvidences={
          inspectDelay
            ? evidences.filter((ev) => ev.activity_id === inspectDelay.activity_id)
            : []
        }
        latestProgressRecord={
          inspectDelay
            ? (() => {
                const match = activityInsights.find(
                  (i) => i.activity.id === inspectDelay.activity_id
                );
                return match ? match.latestManual || match.latestAi : null;
              })()
            : null
        }
        isOwnerManager={isOwnerManager}
        onInspectEvidence={(evId) => setInspectEvidenceId(evId)}
      />
    </div>
  );
}
