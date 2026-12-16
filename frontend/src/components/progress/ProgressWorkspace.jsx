import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  fetchActivityProgressHistory,
  fetchProjectActivities,
  fetchProjectAnalysisResults,
  fetchProjectEvidence,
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
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { CheckShieldIcon } from '../ui/Icons';
import { SelectInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import { ConfirmProgressModal } from './ConfirmProgressModal';
import { ReviewAiProgressModal } from './ReviewAiProgressModal';
import './ProgressWorkspace.css';

function TrendChart({ records }) {
  if (!records || records.length < 2) return null;
  const width = 320;
  const height = 84;
  const padX = 12;
  const padY = 12;
  const plotW = width - padX * 2;
  const plotH = height - padY * 2;

  const points = records.map((rec, idx) => {
    const x =
      records.length === 1
        ? padX + plotW / 2
        : padX + (idx / (records.length - 1)) * plotW;
    const pct = Math.max(0, Math.min(100, Number(rec.progress_percentage || 0)));
    const y = padY + (1 - pct / 100) * plotH;
    return { x, y, pct, source: rec.source, id: rec.id };
  });

  const polylinePoints = points.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const firstPct = points[0].pct;
  const lastPct = points[points.length - 1].pct;
  const delta = lastPct - firstPct;

  return (
    <div className="progress-trend-card">
      <div className="progress-trend-card__head">
        <span className="progress-kv__label">Chronological Progress Trend</span>
        <span className="progress-trend-card__delta mono">
          {delta >= 0 ? `+${delta.toFixed(1)}%` : `${delta.toFixed(1)}%`} across{' '}
          {records.length} snapshots
        </span>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="progress-trend-svg"
        role="img"
        aria-label="Progress trend over recorded snapshots"
      >
        <line x1={padX} y1={padY} x2={width - padX} y2={padY} className="progress-trend-grid" />
        <line
          x1={padX}
          y1={padY + plotH / 2}
          x2={width - padX}
          y2={padY + plotH / 2}
          className="progress-trend-grid"
        />
        <line
          x1={padX}
          y1={height - padY}
          x2={width - padX}
          y2={height - padY}
          className="progress-trend-grid"
        />
        <polyline fill="none" points={polylinePoints} className="progress-trend-line" />
        {points.map((pt) => (
          <circle
            key={pt.id}
            cx={pt.x}
            cy={pt.y}
            r="3.8"
            className={
              pt.source === 'manual_confirmation'
                ? 'progress-trend-dot--manual'
                : 'progress-trend-dot--ai'
            }
          />
        ))}
      </svg>
      <div className="progress-trend-legend mono">
        <span>
          <i className="progress-dot-swatch progress-dot-swatch--manual" /> Manager Confirmed
        </span>
        <span>
          <i className="progress-dot-swatch progress-dot-swatch--ai" /> AI Estimate
        </span>
      </div>
    </div>
  );
}

export function ProgressWorkspace() {
  const { user, isAuthenticated } = useAuthSession();
  const isManager = user?.role === 'project_manager';

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [filterActivityId, setFilterActivityId] = useState('');
  const [filterSource, setFilterSource] = useState('');

  const [activities, setActivities] = useState([]);
  const [historyByActivity, setHistoryByActivity] = useState({});
  const [analysisResults, setAnalysisResults] = useState([]);
  const [evidences, setEvidences] = useState([]);

  const [loadingProjects, setLoadingProjects] = useState(false);
  const [loadingData, setLoadingData] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Inspection, confirmation & AI review modals
  const [confirmTargetActivity, setConfirmTargetActivity] = useState(null);
  const [reviewTarget, setReviewTarget] = useState(null);
  const [inspectEvidenceId, setInspectEvidenceId] = useState(null);
  const [inspectResult, setInspectResult] = useState(null);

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

  const loadProgressWorkspace = useCallback(async () => {
    if (!isAuthenticated || !selectedProjectId) {
      setActivities([]);
      setHistoryByActivity({});
      setAnalysisResults([]);
      setEvidences([]);
      return;
    }

    setLoadingData(true);
    setError('');
    try {
      const [actList, resList, evList] = await Promise.all([
        fetchProjectActivities(selectedProjectId),
        fetchProjectAnalysisResults(selectedProjectId),
        fetchProjectEvidence(selectedProjectId),
      ]);

      const nextActivities = Array.isArray(actList) ? actList : [];
      const nextResults = Array.isArray(resList) ? resList : [];
      const nextEvidences = Array.isArray(evList) ? evList : [];

      setActivities(nextActivities);
      setAnalysisResults(nextResults);
      setEvidences(nextEvidences);

      if (nextActivities.length > 0) {
        const entries = await Promise.all(
          nextActivities.map(async (act) => {
            try {
              const rows = await fetchActivityProgressHistory(selectedProjectId, act.id);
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
      setError(err.message || 'Unable to load progress records.');
    } finally {
      setLoadingData(false);
    }
  }, [isAuthenticated, selectedProjectId]);

  useEffect(() => {
    loadProgressWorkspace();
  }, [loadProgressWorkspace]);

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

  // Map analysis_job_id -> AnalysisResultResponse & activity_id -> latest AnalysisResultResponse with diagnostics
  const { resultByJobId, latestAggregationByActivity } = useMemo(() => {
    const byJob = {};
    const latestByAct = {};
    const sorted = [...analysisResults].sort((a, b) => (a.id || 0) - (b.id || 0));
    sorted.forEach((res) => {
      if (res.analysis_job_id) {
        byJob[res.analysis_job_id] = res;
      }
      if (res.activity_id && res.progress_aggregation) {
        latestByAct[res.activity_id] = res;
      }
    });
    return { resultByJobId: byJob, latestAggregationByActivity: latestByAct };
  }, [analysisResults]);

  // Compute authoritative progress authority per activity:
  // latest manual_confirmation > latest approved/corrected ai_estimate > activity.progress fallback
  const activitySummaries = useMemo(() => {
    return activities.map((act) => {
      const history = historyByActivity[act.id] || [];
      const manualRecords = history.filter((r) => r.source === 'manual_confirmation');
      const aiRecords = history.filter((r) => r.source === 'ai_estimate');
      const approvedAiRecords = aiRecords.filter(
        (r) => r.approval_status === 'approved' || r.approval_status === 'corrected'
      );
      const latestManual =
        manualRecords.length > 0 ? manualRecords[manualRecords.length - 1] : null;
      const latestAi = aiRecords.length > 0 ? aiRecords[aiRecords.length - 1] : null;
      const latestApprovedAi =
        approvedAiRecords.length > 0
          ? approvedAiRecords[approvedAiRecords.length - 1]
          : null;

      let authoritativePct = Number(act.progress || 0);
      let authoritativeSource = 'schedule_default';
      let authoritativeRecord = null;

      if (latestManual) {
        authoritativePct = Number(latestManual.progress_percentage);
        authoritativeSource = 'manual_confirmation';
        authoritativeRecord = latestManual;
      } else if (latestApprovedAi) {
        authoritativePct = Number(
          latestApprovedAi.approved_progress_percentage ?? latestApprovedAi.progress_percentage
        );
        authoritativeSource = 'ai_estimate';
        authoritativeRecord = latestApprovedAi;
      }

      return {
        activity: act,
        history,
        latestManual,
        latestAi,
        latestApprovedAi,
        authoritativePct,
        authoritativeSource,
        authoritativeRecord,
        latestResult: latestAggregationByActivity[act.id] || null,
      };
    });
  }, [activities, historyByActivity, latestAggregationByActivity]);

  const projectOverview = useMemo(() => {
    const count = activitySummaries.length;
    const confirmedCount = activitySummaries.filter((s) => Boolean(s.latestManual)).length;
    const allRecords = Object.values(historyByActivity).flat();
    const aiSnapshotCount = allRecords.filter((r) => r.source === 'ai_estimate').length;
    const avgAuthoritative =
      count > 0
        ? activitySummaries.reduce((sum, s) => sum + s.authoritativePct, 0) / count
        : null;

    return {
      activityCount: count,
      confirmedCount,
      aiSnapshotCount,
      totalSnapshots: allRecords.length,
      avgAuthoritative,
    };
  }, [activitySummaries, historyByActivity]);

  const visibleActivitySummaries = useMemo(() => {
    if (!filterActivityId) return activitySummaries;
    return activitySummaries.filter(
      (s) => String(s.activity.id) === String(filterActivityId)
    );
  }, [activitySummaries, filterActivityId]);

  const chronologicalHistory = useMemo(() => {
    const targetActs = filterActivityId
      ? [Number(filterActivityId)]
      : activities.map((a) => a.id);

    const combined = [];
    targetActs.forEach((actId) => {
      const rows = historyByActivity[actId] || [];
      rows.forEach((row) => {
        if (filterSource && row.source !== filterSource) return;
        combined.push(row);
      });
    });

    combined.sort((a, b) => {
      const tA = new Date(a.recorded_at || 0).getTime();
      const tB = new Date(b.recorded_at || 0).getTime();
      if (tA !== tB) return tA - tB;
      return (a.id || 0) - (b.id || 0);
    });
    return combined;
  }, [activities, historyByActivity, filterActivityId, filterSource]);

  const reverseChronologicalHistory = useMemo(
    () => [...chronologicalHistory].reverse(),
    [chronologicalHistory]
  );

  if (!isAuthenticated) {
    return (
      <Panel>
        <PanelHeader
          title="Progress Monitoring"
          subtitle="Sign in to inspect project progress trends, AI estimates, and manager-confirmed progress authority."
          actions={<Badge tone="blueprint">Auth Required</Badge>}
        />
        <PanelBody>
          <div className="progress-auth-gate">
            <p className="progress-empty">
              Your session is signed out. Sign in with your SiteSightAI account to view live
              project progress records.
            </p>
            <div className="progress-auth-actions">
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
    <div className="progress-workspace">
      {/* 1. Project Progress Overview & Filters */}
      <Panel>
        <PanelHeader
          title="Construction Progress Monitoring"
          subtitle="Compare deterministic AI progress estimates against authoritative manager-confirmed snapshots."
          actions={
            <Badge tone="on_track">
              {isManager ? 'Project Manager' : 'Site Engineer'}
            </Badge>
          }
        />
        <PanelBody>
          {notice && (
            <div className="progress-alert progress-alert--ok" role="status">
              <span>{notice}</span>
            </div>
          )}

          {error && (
            <div className="progress-alert progress-alert--error" role="alert">
              <span>{error}</span>
              <Button variant="secondary" size="sm" onClick={loadProgressWorkspace}>
                Retry
              </Button>
            </div>
          )}

          <div className="progress-filters">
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
              <option value="">All Activities ({activities.length})</option>
              {activities.map((act) => (
                <option key={act.id} value={act.id}>
                  {act.name}
                </option>
              ))}
            </SelectInput>
          </div>

          <div className="progress-summary-grid">
            <div className="progress-stat">
              <span className="progress-kv__label">Project Avg (Authoritative)</span>
              <strong className="progress-stat__val mono">
                {projectOverview.avgAuthoritative !== null
                  ? formatPct(projectOverview.avgAuthoritative)
                  : '—'}
              </strong>
            </div>
            <div className="progress-stat">
              <span className="progress-kv__label">Manager Confirmed</span>
              <strong className="progress-stat__val mono">
                {projectOverview.confirmedCount}/{projectOverview.activityCount} activities
              </strong>
            </div>
            <div className="progress-stat">
              <span className="progress-kv__label">AI Estimates</span>
              <strong className="progress-stat__val mono">
                {projectOverview.aiSnapshotCount}
              </strong>
            </div>
            <div className="progress-stat">
              <span className="progress-kv__label">History Snapshots</span>
              <strong className="progress-stat__val mono">
                {projectOverview.totalSnapshots}
              </strong>
            </div>
          </div>

          {projectOverview.avgAuthoritative !== null && (
            <div className="progress-project-bar-wrap">
              <div className="progress-project-bar-meta mono">
                <span>
                  Mean across {projectOverview.activityCount} project activities
                </span>
                <strong>{formatPct(projectOverview.avgAuthoritative)}</strong>
              </div>
              <div className="progress-track" aria-hidden="true">
                <div
                  className="progress-fill progress-fill--manual"
                  style={{
                    width: `${Math.max(
                      0,
                      Math.min(100, projectOverview.avgAuthoritative)
                    )}%`,
                  }}
                />
              </div>
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* 2. Activity-Level Progress & Component Breakdown */}
      <Panel>
        <PanelHeader
          title="Activity Progress & Authority"
          subtitle="Manager-confirmed progress takes precedence over AI estimates."
          actions={<Badge tone="neutral">{visibleActivitySummaries.length} Activities</Badge>}
        />
        <PanelBody>
          {loadingData ? (
            <p className="progress-empty">Loading activity progress records...</p>
          ) : visibleActivitySummaries.length === 0 ? (
            <p className="progress-empty">
              {selectedProjectId
                ? 'No activities found for this project yet.'
                : 'Select a project to inspect activity progress.'}
            </p>
          ) : (
            <div className="progress-activity-list">
              {visibleActivitySummaries.map(
                ({
                  activity,
                  latestManual,
                  latestAi,
                  authoritativePct,
                  authoritativeSource,
                  latestResult,
                }) => {
                  const agg = latestResult?.progress_aggregation || null;
                  const componentEstimates = Array.isArray(agg?.component_estimates)
                    ? agg.component_estimates
                    : [];

                  return (
                    <article key={activity.id} className="progress-activity-card">
                      <div className="progress-card__top">
                        <div>
                          <strong className="progress-card__title">{activity.name}</strong>
                          <span className="progress-card__sub mono">
                            {activity.planned_start_date} &rarr; {activity.planned_end_date} ·{' '}
                            {formatLabel(activity.status)}
                          </span>
                        </div>
                        <Badge
                          tone={
                            authoritativeSource === 'manual_confirmation'
                              ? 'on_track'
                              : authoritativeSource === 'ai_estimate'
                                ? 'blueprint'
                                : latestAi?.approval_status === 'pending_approval'
                                  ? 'at_risk'
                                  : 'neutral'
                          }
                        >
                          {authoritativeSource === 'manual_confirmation'
                            ? 'Authoritative: Approved'
                            : authoritativeSource === 'ai_estimate'
                              ? 'Approved AI Est.'
                              : latestAi?.approval_status === 'pending_approval'
                                ? 'AI Pending Approval'
                                : 'No Approved Progress'}
                        </Badge>
                      </div>

                      <div className="progress-bar-row">
                        <div className="progress-track" aria-hidden="true">
                          <div
                            className={`progress-fill ${
                              authoritativeSource === 'manual_confirmation'
                                ? 'progress-fill--manual'
                                : 'progress-fill--ai'
                            }`}
                            style={{
                              width: `${Math.max(0, Math.min(100, authoritativePct))}%`,
                            }}
                          />
                        </div>
                        <strong className="progress-bar-row__pct mono tabular">
                          {formatPct(authoritativePct)}
                        </strong>
                      </div>

                      {/* Two-column distinction: Manager Confirmed vs AI Estimate */}
                      <div className="progress-two-col">
                        <div className="progress-kv progress-kv--manual">
                          <span className="progress-kv__label">
                            Manager Confirmed (Authoritative)
                          </span>
                          <strong className="progress-kv__val mono">
                            {latestManual
                              ? formatPct(latestManual.progress_percentage)
                              : 'Not confirmed'}
                          </strong>
                          <span className="progress-kv__meta">
                            {latestManual
                              ? `Confirmed ${formatTimestamp(latestManual.recorded_at)}`
                              : 'Pending manager verification'}
                          </span>
                        </div>

                        <div className="progress-kv progress-kv--ai">
                          <span className="progress-kv__label">
                            AI Estimate (
                            {latestAi
                              ? formatLabel(latestAi.approval_status || 'pending_approval')
                              : 'Advisory'}
                            )
                          </span>
                          <strong className="progress-kv__val mono">
                            {latestAi
                              ? formatPct(latestAi.progress_percentage)
                              : agg?.status === 'insufficient_evidence'
                                ? 'Insufficient evidence'
                                : 'No AI estimate'}
                          </strong>
                          <span className="progress-kv__meta">
                            {latestAi?.reviewed_at
                              ? `Reviewed ${formatTimestamp(latestAi.reviewed_at)}`
                              : latestAi?.approval_status === 'pending_approval'
                                ? 'Awaiting manager approval'
                                : latestAi?.confidence_score !== null &&
                                    latestAi?.confidence_score !== undefined
                                  ? `Conf. ${formatRatioPct(latestAi.confidence_score)}`
                                  : agg
                                    ? `Coverage ${formatRatioPct(agg.effective_coverage_ratio)}`
                                    : 'Vision pipeline not run'}
                          </span>
                        </div>
                      </div>

                      {/* Component-level progress & aggregation details */}
                      {agg && (
                        <div className="progress-agg-box">
                          <div className="progress-agg-box__head">
                            <span className="progress-kv__label">
                              Component Aggregation ({formatLabel(agg.status)})
                            </span>
                            <span className="mono progress-agg-box__cov">
                              Coverage {formatRatioPct(agg.effective_coverage_ratio)}
                            </span>
                          </div>
                          {componentEstimates.length > 0 && (
                            <div className="progress-comp-grid">
                              {componentEstimates.map((comp) => (
                                <div
                                  key={comp.component_type}
                                  className="progress-comp-chip"
                                >
                                  <span className="progress-comp-chip__name">
                                    {comp.component_type}
                                  </span>
                                  <strong className="mono">
                                    {comp.estimated_progress !== null &&
                                    comp.estimated_progress !== undefined
                                      ? formatPct(comp.estimated_progress)
                                      : 'N/A'}
                                  </strong>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}

                      <div className="progress-card__actions">
                        {latestAi?.evidence_id && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setInspectEvidenceId(latestAi.evidence_id)}
                          >
                            Inspect Evidence
                          </Button>
                        )}
                        {latestResult && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setInspectResult(latestResult)}
                          >
                            Aggregation Details
                          </Button>
                        )}
                        {isOwnerManager && latestAi && (
                          <Button
                            variant={
                              latestAi.approval_status === 'pending_approval'
                                ? 'primary'
                                : 'secondary'
                            }
                            size="sm"
                            onClick={() =>
                              setReviewTarget({ activity, record: latestAi })
                            }
                          >
                            {latestAi.approval_status === 'pending_approval'
                              ? 'Approve / Correct AI'
                              : 'Review AI Estimate'}
                          </Button>
                        )}
                        {isOwnerManager && (
                          <Button
                            variant={
                              latestAi?.approval_status === 'pending_approval'
                                ? 'secondary'
                                : 'primary'
                            }
                            size="sm"
                            onClick={() => setConfirmTargetActivity(activity)}
                          >
                            <CheckShieldIcon size={14} />
                            <span>Confirm Progress</span>
                          </Button>
                        )}
                      </div>
                    </article>
                  );
                }
              )}
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* 3. Progress History & Trends Over Time */}
      <Panel>
        <PanelHeader
          title="Progress History & Trends"
          subtitle="Preserved timeline of AI estimates and manager confirmations linked to evidence and analysis."
          actions={
            <select
              aria-label="Filter history by source"
              className="progress-source-select"
              value={filterSource}
              onChange={(event) => setFilterSource(event.target.value)}
            >
              <option value="">All Sources</option>
              <option value="manual_confirmation">Manager Confirmed</option>
              <option value="ai_estimate">AI Estimate</option>
            </select>
          }
        />
        <PanelBody>
          {filterActivityId && <TrendChart records={chronologicalHistory} />}

          {!filterActivityId && chronologicalHistory.length >= 2 && (
            <p className="progress-hint">
              Select a single activity above to view its plotted trend chart across time.
            </p>
          )}

          {loadingData ? (
            <p className="progress-empty">Loading historical snapshots...</p>
          ) : reverseChronologicalHistory.length === 0 ? (
            <p className="progress-empty">
              No progress history records match the current project or filter.
            </p>
          ) : (
            <div className="progress-history-list">
              {reverseChronologicalHistory.map((rec) => {
                const isManual = rec.source === 'manual_confirmation';
                const linkedEv = rec.evidence_id ? evidenceMap[rec.evidence_id] : null;
                const linkedResult = rec.analysis_job_id
                  ? resultByJobId[rec.analysis_job_id]
                  : null;

                return (
                  <article key={rec.id} className="progress-history-row">
                    <div className="progress-card__top">
                      <div>
                        <strong className="progress-card__title">
                          {activityMap[rec.activity_id]?.name ||
                            `Activity #${rec.activity_id}`}
                        </strong>
                        <span className="progress-card__sub mono">
                          {formatTimestamp(rec.recorded_at)}
                        </span>
                      </div>
                      <div className="progress-history-badges">
                        <Badge tone={isManual ? 'on_track' : 'blueprint'}>
                          {isManual ? 'Manager Confirmed' : 'AI Estimate'}
                        </Badge>
                        {!isManual && rec.approval_status && (
                          <Badge
                            tone={
                              rec.approval_status === 'approved' ||
                              rec.approval_status === 'corrected'
                                ? 'on_track'
                                : rec.approval_status === 'rejected'
                                  ? 'delayed'
                                  : 'at_risk'
                            }
                          >
                            {formatLabel(rec.approval_status)}
                          </Badge>
                        )}
                        <strong className="progress-history-pct mono tabular">
                          {formatPct(rec.progress_percentage)}
                        </strong>
                      </div>
                    </div>

                    {(rec.remaining_work_estimate || rec.notes) && (
                      <div className="progress-history-notes">
                        {rec.remaining_work_estimate && (
                          <span>
                            <strong>Remaining:</strong> {rec.remaining_work_estimate}
                          </span>
                        )}
                        {rec.notes && <span>{rec.notes}</span>}
                      </div>
                    )}

                    <div className="progress-history-footer">
                      <span className="mono progress-history-ref">
                        {isManual
                          ? `Confirmed by user #${rec.recorded_by_id ?? '—'}`
                          : rec.reviewed_at
                            ? `Reviewed by user #${rec.reviewed_by_id ?? '—'} · ${formatTimestamp(rec.reviewed_at)}`
                            : rec.confidence_score !== null &&
                                rec.confidence_score !== undefined
                              ? `Confidence ${formatRatioPct(rec.confidence_score)} · Pending approval`
                              : 'AI Snapshot · Pending approval'}
                        {rec.schedule_version_id
                          ? ` · Baseline #${rec.schedule_version_id}`
                          : ''}
                      </span>

                      <div className="progress-card__actions">
                        {isOwnerManager && !isManual && activityMap[rec.activity_id] && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() =>
                              setReviewTarget({
                                activity: activityMap[rec.activity_id],
                                record: rec,
                              })
                            }
                          >
                            Review
                          </Button>
                        )}
                        {rec.evidence_id && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setInspectEvidenceId(rec.evidence_id)}
                          >
                            {linkedEv
                              ? `Evidence: ${linkedEv.original_filename}`
                              : `Evidence #${rec.evidence_id}`}
                          </Button>
                        )}
                        {linkedResult && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setInspectResult(linkedResult)}
                          >
                            Analysis #{linkedResult.id}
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
      <ConfirmProgressModal
        open={Boolean(confirmTargetActivity)}
        onClose={() => setConfirmTargetActivity(null)}
        projectId={selectedProjectId}
        activity={confirmTargetActivity}
        activityEvidences={
          confirmTargetActivity
            ? evidences.filter((ev) => ev.activity_id === confirmTargetActivity.id)
            : []
        }
        currentAuthoritative={
          confirmTargetActivity
            ? activitySummaries.find((s) => s.activity.id === confirmTargetActivity.id)
                ?.authoritativeRecord
            : null
        }
        onConfirmed={async (saved) => {
          setNotice(
            `Confirmed ${saved.progress_percentage}% progress for "${
              activityMap[saved.activity_id]?.name || `Activity #${saved.activity_id}`
            }".`
          );
          await loadProgressWorkspace();
        }}
      />

      <ReviewAiProgressModal
        open={Boolean(reviewTarget)}
        onClose={() => setReviewTarget(null)}
        projectId={selectedProjectId}
        activity={reviewTarget?.activity || null}
        aiRecord={reviewTarget?.record || null}
        onInspectEvidence={(evId) => setInspectEvidenceId(evId)}
        onReviewed={async (saved) => {
          const decisionLabel = formatLabel(saved?.ai_record?.approval_status || 'reviewed');
          const actName =
            activityMap[saved?.ai_record?.activity_id]?.name ||
            `Activity #${saved?.ai_record?.activity_id}`;
          setNotice(`AI progress estimate for "${actName}" marked ${decisionLabel}.`);
          await loadProgressWorkspace();
        }}
      />

      <AnalysisResultDetailModal
        open={Boolean(inspectResult)}
        onClose={() => setInspectResult(null)}
        result={inspectResult}
        activityName={
          inspectResult ? activityMap[inspectResult.activity_id]?.name : ''
        }
        progressPair={
          inspectResult
            ? (() => {
                const summary = activitySummaries.find(
                  (s) => s.activity.id === inspectResult.activity_id
                );
                return summary
                  ? {
                      aiEstimate: summary.latestAi,
                      manualConfirmation: summary.latestManual,
                    }
                  : null;
              })()
            : null
        }
        onInspectEvidence={(evId) => setInspectEvidenceId(evId)}
      />

      <EvidenceInspectModal
        open={Boolean(inspectEvidenceId)}
        onClose={() => setInspectEvidenceId(null)}
        projectId={selectedProjectId}
        evidenceId={inspectEvidenceId}
      />
    </div>
  );
}
