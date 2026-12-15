import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  fetchActivityProgressHistory,
  fetchProjectActivities,
  fetchProjectAnalysisJobs,
  fetchProjectAnalysisResults,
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
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { ArrowRightIcon, PinIcon, PlusIcon } from '../ui/Icons';
import { SelectInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import './SiteEngineerWorkspace.css';

function verificationTone(status) {
  if (status === 'verified') return 'on_track';
  if (status === 'rejected' || status === 'outside_geofence') return 'delayed';
  return 'at_risk';
}

function verificationLabel(status) {
  if (status === 'verified') return 'Verified';
  if (status === 'rejected' || status === 'outside_geofence') return 'Rejected';
  return 'Unverified';
}

export function SiteEngineerWorkspace() {
  const { user } = useAuthSession();

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [activities, setActivities] = useState([]);
  const [milestones, setMilestones] = useState([]);
  const [evidences, setEvidences] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [results, setResults] = useState([]);
  const [progressByActivity, setProgressByActivity] = useState({});

  const [loadingProjects, setLoadingProjects] = useState(false);
  const [loadingProjectData, setLoadingProjectData] = useState(false);
  const [error, setError] = useState('');

  const [inspectEvidenceId, setInspectEvidenceId] = useState(null);
  const [inspectResult, setInspectResult] = useState(null);

  const selectedProject = useMemo(
    () => projects.find((p) => String(p.id) === String(selectedProjectId)) || null,
    [projects, selectedProjectId]
  );

  const loadAssignedProjects = useCallback(async () => {
    setLoadingProjects(true);
    setError('');
    try {
      const list = await fetchProjectsForUser('site_engineer');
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
      setError(err.message || 'Unable to load assigned projects.');
    } finally {
      setLoadingProjects(false);
    }
  }, []);

  useEffect(() => {
    loadAssignedProjects();
  }, [loadAssignedProjects]);

  const loadSelectedProjectData = useCallback(async () => {
    if (!selectedProjectId) {
      setActivities([]);
      setMilestones([]);
      setEvidences([]);
      setJobs([]);
      setResults([]);
      setProgressByActivity({});
      return;
    }

    setLoadingProjectData(true);
    setError('');
    try {
      const [actList, msList, evList, jobList, resList] = await Promise.all([
        fetchProjectActivities(selectedProjectId),
        fetchProjectMilestones(selectedProjectId),
        fetchProjectEvidence(selectedProjectId),
        fetchProjectAnalysisJobs(selectedProjectId),
        fetchProjectAnalysisResults(selectedProjectId),
      ]);

      const nextActs = Array.isArray(actList) ? actList : [];
      setActivities(nextActs);
      setMilestones(Array.isArray(msList) ? msList : []);
      setEvidences(Array.isArray(evList) ? evList : []);
      setJobs(Array.isArray(jobList) ? jobList : []);
      setResults(Array.isArray(resList) ? resList : []);

      if (nextActs.length > 0) {
        const pairs = await Promise.all(
          nextActs.map(async (act) => {
            try {
              const history = await fetchActivityProgressHistory(
                selectedProjectId,
                act.id
              );
              const rows = Array.isArray(history) ? history : [];
              const manual = rows.filter((r) => r.source === 'manual_confirmation');
              const ai = rows.filter((r) => r.source === 'ai_estimate');
              return [
                act.id,
                {
                  manualConfirmation:
                    manual.length > 0 ? manual[manual.length - 1] : null,
                  aiEstimate: ai.length > 0 ? ai[ai.length - 1] : null,
                },
              ];
            } catch {
              return [act.id, { manualConfirmation: null, aiEstimate: null }];
            }
          })
        );
        setProgressByActivity(Object.fromEntries(pairs));
      } else {
        setProgressByActivity({});
      }
    } catch (err) {
      setError(err.message || 'Unable to load assigned project schedule and evidence.');
    } finally {
      setLoadingProjectData(false);
    }
  }, [selectedProjectId]);

  useEffect(() => {
    loadSelectedProjectData();
  }, [loadSelectedProjectData]);

  const orderedActivities = useMemo(() => {
    return [...activities].sort((a, b) =>
      (a.planned_start_date || '').localeCompare(b.planned_start_date || '')
    );
  }, [activities]);

  const activityMap = useMemo(() => {
    const map = {};
    activities.forEach((a) => {
      map[a.id] = a;
    });
    return map;
  }, [activities]);

  const myUploads = useMemo(() => {
    const mine = evidences.filter((ev) =>
      user?.id ? Number(ev.uploaded_by_id) === Number(user.id) : true
    );
    return [...mine].sort((a, b) => {
      const tA = new Date(a.uploaded_at || a.captured_at || 0).getTime();
      const tB = new Date(b.uploaded_at || b.captured_at || 0).getTime();
      if (tB !== tA) return tB - tA;
      return (b.id || 0) - (a.id || 0);
    });
  }, [evidences, user?.id]);

  const verifiedUploadCount = useMemo(
    () =>
      myUploads.filter((ev) => ev.location_verification_status === 'verified')
        .length,
    [myUploads]
  );

  const orderedMilestones = useMemo(() => {
    return [...milestones]
      .sort((a, b) => (a.planned_date || '').localeCompare(b.planned_date || ''))
      .slice(0, 4);
  }, [milestones]);

  return (
    <div className="eng-workspace">
      {/* 1. Compact Header & Summary */}
      <Panel>
        <PanelHeader
          title="Site Engineer Workspace"
          subtitle={`Signed in as ${user?.username || 'Site Engineer'} · Assigned projects, schedules, GPS uploads, and analysis status.`}
          actions={
            selectedProject ? (
              <Link to={`/app/evidence?projectId=${selectedProject.id}`}>
                <Button variant="primary" size="sm">
                  <PlusIcon size={14} />
                  <span>Upload Evidence</span>
                </Button>
              </Link>
            ) : (
              <Badge tone="on_track">Site Engineer</Badge>
            )
          }
        />
        <PanelBody>
          {error && (
            <div className="eng-alert eng-alert--error" role="alert">
              <span>{error}</span>
              <Button variant="secondary" size="sm" onClick={loadAssignedProjects}>
                Retry
              </Button>
            </div>
          )}

          <div className="eng-project-picker">
            <SelectInput
              label="Assigned Project"
              value={selectedProjectId}
              disabled={loadingProjects || projects.length === 0}
              onChange={(event) => setSelectedProjectId(event.target.value)}
            >
              {projects.length === 0 ? (
                <option value="">No assigned projects</option>
              ) : (
                projects.map((proj) => (
                  <option key={proj.id} value={proj.id}>
                    {proj.name}
                  </option>
                ))
              )}
            </SelectInput>
          </div>

          <div className="eng-summary-grid">
            <div className="eng-stat">
              <span className="eng-kv__label">Assigned Sites</span>
              <strong className="eng-stat__val mono">{projects.length}</strong>
            </div>
            <div className="eng-stat">
              <span className="eng-kv__label">Activities</span>
              <strong className="eng-stat__val mono">{activities.length}</strong>
            </div>
            <div className="eng-stat">
              <span className="eng-kv__label">My Uploads / Verified</span>
              <strong className="eng-stat__val mono">
                {myUploads.length} / {verifiedUploadCount}
              </strong>
            </div>
            <div className="eng-stat">
              <span className="eng-kv__label">Jobs / Results</span>
              <strong className="eng-stat__val mono">
                {jobs.length} / {results.length}
              </strong>
            </div>
          </div>

          {selectedProject && (
            <div className="eng-site-strip">
              <div>
                <span className="eng-kv__label">Site Address & Geofence</span>
                <span className="eng-site-strip__val">
                  {selectedProject.location || 'Address not set'} ·{' '}
                  <span className="mono">
                    {selectedProject.geofence_radius_meters} m radius
                  </span>
                </span>
              </div>
              <Link
                to={`/app/projects/${selectedProject.id}`}
                className="eng-inline-link mono"
              >
                <span>Schedule</span>
                <ArrowRightIcon size={12} />
              </Link>
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* 2. Assigned Project Schedule & Quick Evidence Upload */}
      <Panel>
        <PanelHeader
          title="Assigned Schedule & Activities"
          subtitle="Select an activity to submit geofenced construction evidence."
          actions={<Badge tone="neutral">{orderedActivities.length} Activities</Badge>}
        />
        <PanelBody>
          {loadingProjectData ? (
            <p className="eng-empty">Loading assigned schedule...</p>
          ) : orderedActivities.length === 0 ? (
            <p className="eng-empty">
              {projects.length === 0
                ? 'No projects are assigned to your account yet.'
                : 'No activities have been scheduled for this assigned project.'}
            </p>
          ) : (
            <div className="eng-list">
              {orderedActivities.map((act) => {
                const prog = progressByActivity[act.id];
                const authoritative = prog?.manualConfirmation || prog?.aiEstimate;
                const displayPct = authoritative
                  ? Number(authoritative.progress_percentage)
                  : Number(act.progress || 0);
                const authorityLabel = prog?.manualConfirmation
                  ? 'Confirmed'
                  : prog?.aiEstimate
                    ? 'AI Est.'
                    : 'Schedule';

                return (
                  <article key={act.id} className="eng-row-card">
                    <div className="eng-row-card__top">
                      <div>
                        <strong className="eng-row-card__title">{act.name}</strong>
                        <span className="eng-row-card__sub mono">
                          {act.planned_start_date} &rarr; {act.planned_end_date} ·{' '}
                          {formatLabel(act.status)}
                        </span>
                      </div>
                      <Badge
                        tone={
                          prog?.manualConfirmation
                            ? 'on_track'
                            : prog?.aiEstimate
                              ? 'blueprint'
                              : 'neutral'
                        }
                      >
                        {formatPct(displayPct)} ({authorityLabel})
                      </Badge>
                    </div>

                    <div className="eng-row-card__actions">
                      <Link
                        to={`/app/evidence?projectId=${selectedProjectId}&activityId=${act.id}`}
                      >
                        <Button variant="primary" size="sm">
                          <PinIcon size={13} />
                          <span>Upload Evidence</span>
                        </Button>
                      </Link>
                    </div>
                  </article>
                );
              })}
            </div>
          )}

          {orderedMilestones.length > 0 && (
            <div className="eng-milestones-box">
              <span className="eng-kv__label">Upcoming Milestones</span>
              <div className="eng-milestones-grid">
                {orderedMilestones.map((ms) => (
                  <div key={ms.id} className="eng-ms-chip">
                    <span className="eng-ms-chip__name">{ms.name}</span>
                    <span className="mono eng-ms-chip__date">
                      {ms.planned_date} · {formatLabel(ms.status)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* 3. Upload History & GPS Verification Status */}
      <Panel>
        <PanelHeader
          title="My Upload History & GPS Status"
          subtitle="Recent evidence submissions and authoritative geofence verification outcomes."
          actions={
            <Link to="/app/evidence" className="eng-inline-link mono">
              <span>Full Vault</span>
              <ArrowRightIcon size={12} />
            </Link>
          }
        />
        <PanelBody>
          {loadingProjectData ? (
            <p className="eng-empty">Loading upload history...</p>
          ) : myUploads.length === 0 ? (
            <p className="eng-empty">
              You have not uploaded evidence for this project yet.
            </p>
          ) : (
            <div className="eng-list">
              {myUploads.slice(0, 6).map((ev) => (
                <article key={ev.id} className="eng-row-card">
                  <div className="eng-row-card__top">
                    <div>
                      <strong className="eng-row-card__title">
                        {ev.original_filename}
                      </strong>
                      <span className="eng-row-card__sub mono">
                        {activityMap[ev.activity_id]?.name || `Activity #${ev.activity_id}`} ·{' '}
                        {formatTimestamp(ev.uploaded_at || ev.captured_at)}
                      </span>
                    </div>
                    <Badge tone={verificationTone(ev.location_verification_status)}>
                      {verificationLabel(ev.location_verification_status)}
                    </Badge>
                  </div>

                  <div className="eng-row-card__meta-actions">
                    <span className="mono eng-kv__meta">
                      {ev.gps_accuracy_meters !== null &&
                      ev.gps_accuracy_meters !== undefined
                        ? `Accuracy ±${ev.gps_accuracy_meters}m`
                        : 'Accuracy N/A'}{' '}
                      ·{' '}
                      {ev.distance_meters !== null && ev.distance_meters !== undefined
                        ? `${ev.distance_meters}m from pin`
                        : '—'}
                    </span>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setInspectEvidenceId(ev.id)}
                    >
                      Inspect
                    </Button>
                  </div>
                </article>
              ))}
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* 4. Relevant Progress & Analysis Information */}
      <Panel>
        <PanelHeader
          title="Analysis & Progress Summary"
          subtitle="Persisted AI vision observations and deterministic progress aggregation."
          actions={
            <Link to="/app/analysis" className="eng-inline-link mono">
              <span>All Analysis</span>
              <ArrowRightIcon size={12} />
            </Link>
          }
        />
        <PanelBody>
          {loadingProjectData ? (
            <p className="eng-empty">Loading analysis records...</p>
          ) : results.length === 0 ? (
            <p className="eng-empty">
              No completed vision analysis results for this project yet.
            </p>
          ) : (
            <div className="eng-list">
              {results.slice(0, 4).map((res) => {
                const agg = res.progress_aggregation;
                const vision = res.result || {};
                return (
                  <article key={res.id} className="eng-row-card">
                    <div className="eng-row-card__top">
                      <div>
                        <strong className="eng-row-card__title">
                          {activityMap[res.activity_id]?.name ||
                            `Activity #${res.activity_id ?? '—'}`}
                        </strong>
                        <span className="eng-row-card__sub mono">
                          Stage: {formatLabel(vision.observed_stage)} · Conf.{' '}
                          {formatRatioPct(vision.overall_confidence ?? res.confidence)}
                        </span>
                      </div>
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
                          {agg.status === 'estimated'
                            ? `${formatPct(agg.estimated_progress)} AI Est.`
                            : formatLabel(agg.status)}
                        </Badge>
                      )}
                    </div>
                    <div className="eng-row-card__actions">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => setInspectResult(res)}
                      >
                        View Result
                      </Button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </PanelBody>
      </Panel>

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
          inspectResult ? activityMap[inspectResult.activity_id]?.name : ''
        }
        progressPair={
          inspectResult ? progressByActivity[inspectResult.activity_id] || null : null
        }
        onInspectEvidence={(evId) => setInspectEvidenceId(evId)}
      />
    </div>
  );
}
