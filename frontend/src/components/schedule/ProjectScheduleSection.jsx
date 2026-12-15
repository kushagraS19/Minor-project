import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  fetchProjectActivities,
  fetchProjectMilestones,
} from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { PlusIcon } from '../ui/Icons';
import { Modal } from '../ui/Modal';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import { ActivityFormModal } from './ActivityFormModal';
import { MilestoneFormModal } from './MilestoneFormModal';
import './ProjectScheduleSection.css';

function getTodayIsoDate() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function classifyActivityTiming(activity, todayIso) {
  const isCompleted =
    activity.status === 'completed' || Number(activity.progress) >= 100;
  if (isCompleted) {
    return { key: 'completed', label: 'Completed', tone: 'on_track' };
  }
  if (activity.planned_end_date && activity.planned_end_date < todayIso) {
    return { key: 'overdue', label: 'Overdue', tone: 'delayed' };
  }
  if (activity.planned_start_date && activity.planned_start_date > todayIso) {
    return { key: 'upcoming', label: 'Upcoming', tone: 'blueprint' };
  }
  return { key: 'active', label: 'In Window', tone: 'on_track' };
}

function getStatusTone(status) {
  if (status === 'completed' || status === 'on_track') return 'on_track';
  if (status === 'at_risk') return 'at_risk';
  if (status === 'delayed') return 'delayed';
  if (status === 'in_progress' || status === 'upcoming') return 'blueprint';
  return 'neutral';
}

function formatStatusLabel(status) {
  if (!status) return 'Pending';
  return status
    .split('_')
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function formatDateTime(isoValue) {
  if (!isoValue) return '—';
  const dt = new Date(isoValue);
  if (Number.isNaN(dt.getTime())) return isoValue;
  return dt.toLocaleString();
}

export function ProjectScheduleSection({ project, isOwnerManager }) {
  const [activities, setActivities] = useState([]);
  const [milestones, setMilestones] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [notice, setNotice] = useState('');

  const [activityFilter, setActivityFilter] = useState('all'); // 'all' | 'overdue' | 'upcoming' | 'completed'
  const [milestoneFilter, setMilestoneFilter] = useState('all'); // 'all' | 'upcoming' | 'completed'

  const [activityModalOpen, setActivityModalOpen] = useState(false);
  const [editingActivity, setEditingActivity] = useState(null);
  const [detailActivity, setDetailActivity] = useState(null);

  const [milestoneModalOpen, setMilestoneModalOpen] = useState(false);
  const [editingMilestone, setEditingMilestone] = useState(null);

  const todayIso = getTodayIsoDate();

  const loadSchedule = useCallback(async () => {
    if (!project?.id) return;
    setLoading(true);
    setLoadError('');
    try {
      const [actList, msList] = await Promise.all([
        fetchProjectActivities(project.id),
        fetchProjectMilestones(project.id),
      ]);
      setActivities(Array.isArray(actList) ? actList : []);
      setMilestones(Array.isArray(msList) ? msList : []);
    } catch (error) {
      setLoadError(error.message || 'Could not load project schedule.');
    } finally {
      setLoading(false);
    }
  }, [project?.id]);

  useEffect(() => {
    loadSchedule();
  }, [loadSchedule]);

  // Chronological order by planned start date, then planned end date, then id
  const orderedActivities = useMemo(() => {
    return [...activities].sort((a, b) => {
      const startCmp = (a.planned_start_date || '').localeCompare(b.planned_start_date || '');
      if (startCmp !== 0) return startCmp;
      const endCmp = (a.planned_end_date || '').localeCompare(b.planned_end_date || '');
      if (endCmp !== 0) return endCmp;
      return (a.id || 0) - (b.id || 0);
    });
  }, [activities]);

  const scheduleSummary = useMemo(() => {
    let overdue = 0;
    let upcoming = 0;
    let completed = 0;
    let progressSum = 0;

    orderedActivities.forEach((act) => {
      const timing = classifyActivityTiming(act, todayIso);
      if (timing.key === 'overdue') overdue += 1;
      if (timing.key === 'upcoming') upcoming += 1;
      if (timing.key === 'completed') completed += 1;
      progressSum += Number(act.progress || 0);
    });

    const avgProgress =
      orderedActivities.length > 0
        ? Math.round(progressSum / orderedActivities.length)
        : 0;

    return {
      total: orderedActivities.length,
      overdue,
      upcoming,
      completed,
      avgProgress,
    };
  }, [orderedActivities, todayIso]);

  const visibleActivities = useMemo(() => {
    if (activityFilter === 'all') return orderedActivities;
    return orderedActivities.filter(
      (act) => classifyActivityTiming(act, todayIso).key === activityFilter
    );
  }, [orderedActivities, activityFilter, todayIso]);

  const orderedMilestones = useMemo(() => {
    return [...milestones].sort((a, b) => {
      const dateCmp = (a.planned_date || '').localeCompare(b.planned_date || '');
      if (dateCmp !== 0) return dateCmp;
      return (a.id || 0) - (b.id || 0);
    });
  }, [milestones]);

  const milestoneCounts = useMemo(() => {
    const completed = orderedMilestones.filter(
      (ms) => ms.status === 'completed' || Boolean(ms.actual_date)
    ).length;
    return {
      all: orderedMilestones.length,
      completed,
      upcoming: orderedMilestones.length - completed,
    };
  }, [orderedMilestones]);

  const visibleMilestones = useMemo(() => {
    if (milestoneFilter === 'all') return orderedMilestones;
    if (milestoneFilter === 'completed') {
      return orderedMilestones.filter(
        (ms) => ms.status === 'completed' || Boolean(ms.actual_date)
      );
    }
    return orderedMilestones.filter(
      (ms) => ms.status !== 'completed' && !ms.actual_date
    );
  }, [orderedMilestones, milestoneFilter]);

  return (
    <div className="project-schedule">
      {/* 1. Compact Schedule Overview & Activity Management */}
      <Panel>
        <PanelHeader
          title="Project Schedule & Activities"
          subtitle="Chronological work schedule with planned dates, progress, and overdue alerts."
          actions={
            isOwnerManager && (
              <Button
                variant="primary"
                size="sm"
                onClick={() => {
                  setEditingActivity(null);
                  setActivityModalOpen(true);
                }}
              >
                <PlusIcon size={14} />
                <span>Add Activity</span>
              </Button>
            )
          }
        />

        <PanelBody>
          {notice && (
            <div className="projects-banner projects-banner--ok" role="status">
              {notice}
            </div>
          )}

          {loadError && (
            <div className="projects-banner projects-banner--error" role="alert">
              <span>{loadError}</span>
              <Button variant="secondary" size="sm" onClick={loadSchedule}>
                Retry
              </Button>
            </div>
          )}

          {/* Compact 2-column summary metrics on mobile (4-column on tablet+) */}
          <div className="schedule-overview-grid">
            <div className="schedule-stat">
              <span className="schedule-stat__label mono">Activities</span>
              <div className="schedule-stat__row">
                <strong className="schedule-stat__val tabular">{scheduleSummary.total}</strong>
                <span className="schedule-stat__sub mono">
                  Avg {scheduleSummary.avgProgress}%
                </span>
              </div>
            </div>
            <div className="schedule-stat">
              <span className="schedule-stat__label mono">Completed</span>
              <div className="schedule-stat__row">
                <strong className="schedule-stat__val tabular">
                  {scheduleSummary.completed}
                </strong>
                <span className="schedule-stat__sub mono">Done</span>
              </div>
            </div>
            <div
              className={`schedule-stat ${
                scheduleSummary.overdue > 0 ? 'schedule-stat--overdue' : ''
              }`}
            >
              <span className="schedule-stat__label mono">Overdue</span>
              <div className="schedule-stat__row">
                <strong className="schedule-stat__val tabular">{scheduleSummary.overdue}</strong>
                <span className="schedule-stat__sub mono">Past end</span>
              </div>
            </div>
            <div className="schedule-stat">
              <span className="schedule-stat__label mono">Upcoming</span>
              <div className="schedule-stat__row">
                <strong className="schedule-stat__val tabular">{scheduleSummary.upcoming}</strong>
                <span className="schedule-stat__sub mono">Scheduled</span>
              </div>
            </div>
          </div>

          {/* Horizontal scrollable filter chips */}
          <div className="schedule-filter-strip" role="tablist" aria-label="Filter activities">
            {[
              { key: 'all', label: `All (${scheduleSummary.total})` },
              { key: 'overdue', label: `Overdue (${scheduleSummary.overdue})` },
              { key: 'upcoming', label: `Upcoming (${scheduleSummary.upcoming})` },
              { key: 'completed', label: `Completed (${scheduleSummary.completed})` },
            ].map((chip) => {
              const active = activityFilter === chip.key;
              return (
                <button
                  key={chip.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  className={`schedule-chip ${active ? 'schedule-chip--active' : ''}`}
                  onClick={() => setActivityFilter(chip.key)}
                >
                  {chip.label}
                </button>
              );
            })}
          </div>

          {loading ? (
            <p className="projects-empty">Loading activities...</p>
          ) : visibleActivities.length === 0 ? (
            <p className="projects-empty">
              {orderedActivities.length === 0
                ? isOwnerManager
                  ? 'No activities added yet. Click "Add Activity" to build the project schedule.'
                  : 'No activities have been scheduled for this project yet.'
                : 'No activities match this schedule filter.'}
            </p>
          ) : (
            <div className="schedule-activity-list">
              {visibleActivities.map((act) => {
                const timing = classifyActivityTiming(act, todayIso);
                const pct = Math.max(0, Math.min(100, Number(act.progress || 0)));
                return (
                  <article
                    key={act.id}
                    className={`schedule-activity-row schedule-activity-row--${timing.key}`}
                  >
                    <div className="schedule-activity-row__top">
                      <strong className="schedule-activity-row__name">{act.name}</strong>
                      <div className="schedule-activity-row__badges">
                        {(timing.key === 'overdue' || timing.key === 'upcoming') && (
                          <Badge tone={timing.tone}>{timing.label}</Badge>
                        )}
                        <Badge tone={getStatusTone(act.status)}>
                          {formatStatusLabel(act.status)}
                        </Badge>
                      </div>
                    </div>

                    <div className="schedule-activity-row__meta mono">
                      <span>
                        {act.planned_start_date} &rarr; {act.planned_end_date}
                      </span>
                      <span className="tabular">{pct}% progress</span>
                    </div>

                    <div className="schedule-progress-track" aria-hidden="true">
                      <div
                        className={`schedule-progress-fill schedule-progress-fill--${
                          timing.key === 'overdue'
                            ? 'delayed'
                            : timing.key === 'completed'
                              ? 'on_track'
                              : 'blueprint'
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>

                    <div className="schedule-activity-row__actions">
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() => setDetailActivity(act)}
                      >
                        Details
                      </Button>
                      {isOwnerManager && (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() => {
                            setEditingActivity(act);
                            setActivityModalOpen(true);
                          }}
                        >
                          Edit
                        </Button>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* 2. Milestone Management */}
      <Panel>
        <PanelHeader
          title="Project Milestones"
          subtitle="Key target dates, upcoming checkpoints, and completed milestones."
          actions={
            isOwnerManager && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setEditingMilestone(null);
                  setMilestoneModalOpen(true);
                }}
              >
                <PlusIcon size={14} />
                <span>Add Milestone</span>
              </Button>
            )
          }
        />

        <PanelBody>
          <div className="schedule-filter-strip" role="tablist" aria-label="Filter milestones">
            {[
              { key: 'all', label: `All (${milestoneCounts.all})` },
              { key: 'upcoming', label: `Upcoming (${milestoneCounts.upcoming})` },
              { key: 'completed', label: `Completed (${milestoneCounts.completed})` },
            ].map((chip) => {
              const active = milestoneFilter === chip.key;
              return (
                <button
                  key={chip.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  className={`schedule-chip ${active ? 'schedule-chip--active' : ''}`}
                  onClick={() => setMilestoneFilter(chip.key)}
                >
                  {chip.label}
                </button>
              );
            })}
          </div>

          {loading ? (
            <p className="projects-empty">Loading milestones...</p>
          ) : visibleMilestones.length === 0 ? (
            <p className="projects-empty">
              {orderedMilestones.length === 0
                ? isOwnerManager
                  ? 'No milestones recorded yet. Add key project checkpoints to track delivery.'
                  : 'No milestones defined for this project yet.'
                : 'No milestones match this filter.'}
            </p>
          ) : (
            <div className="schedule-milestone-list">
              {visibleMilestones.map((ms) => {
                const isDone = ms.status === 'completed' || Boolean(ms.actual_date);
                const isMsOverdue = !isDone && ms.planned_date < todayIso;
                return (
                  <article
                    key={ms.id}
                    className={`schedule-milestone-row ${
                      isMsOverdue ? 'schedule-milestone-row--overdue' : ''
                    }`}
                  >
                    <div className="schedule-milestone-row__head">
                      <strong className="schedule-milestone-row__name">{ms.name}</strong>
                      <div className="schedule-activity-row__badges">
                        {isMsOverdue && <Badge tone="delayed">Overdue</Badge>}
                        <Badge tone={getStatusTone(ms.status)}>
                          {formatStatusLabel(ms.status)}
                        </Badge>
                      </div>
                    </div>

                    <div className="schedule-milestone-row__meta mono">
                      <span>Due {ms.planned_date}</span>
                      <span>
                        {ms.actual_date ? `Actual ${ms.actual_date}` : 'Not closed'}
                      </span>
                    </div>

                    {ms.description && (
                      <p className="schedule-milestone-row__desc">{ms.description}</p>
                    )}

                    {isOwnerManager && (
                      <div className="schedule-activity-row__actions">
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() => {
                            setEditingMilestone(ms);
                            setMilestoneModalOpen(true);
                          }}
                        >
                          Edit Milestone
                        </Button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </PanelBody>
      </Panel>

      {/* Activity Details Modal */}
      <Modal
        open={Boolean(detailActivity)}
        onClose={() => setDetailActivity(null)}
        title={detailActivity?.name || 'Activity Details'}
        subtitle="Planned schedule window, current progress, and notes."
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setDetailActivity(null)}>
              Close
            </Button>
            {isOwnerManager && detailActivity && (
              <Button
                variant="primary"
                size="sm"
                onClick={() => {
                  const target = detailActivity;
                  setDetailActivity(null);
                  setEditingActivity(target);
                  setActivityModalOpen(true);
                }}
              >
                Edit Activity
              </Button>
            )}
          </>
        }
      >
        {detailActivity && (
          <div className="activity-detail-modal">
            <div className="activity-detail-modal__grid">
              <div className="project-detail__stat">
                <span className="project-card__label">Status</span>
                <span className="project-card__value">
                  {formatStatusLabel(detailActivity.status)}
                </span>
              </div>
              <div className="project-detail__stat">
                <span className="project-card__label">Progress</span>
                <span className="project-card__value mono">
                  {Number(detailActivity.progress || 0)}%
                </span>
              </div>
              <div className="project-detail__stat">
                <span className="project-card__label">Planned Start</span>
                <span className="project-card__value mono">
                  {detailActivity.planned_start_date}
                </span>
              </div>
              <div className="project-detail__stat">
                <span className="project-card__label">Planned End</span>
                <span className="project-card__value mono">
                  {detailActivity.planned_end_date}
                </span>
              </div>
            </div>

            <div className="project-detail__desc-box">
              <span className="project-card__label">Description</span>
              <p className="project-detail__desc">
                {detailActivity.description || 'No description provided for this activity.'}
              </p>
            </div>

            <div className="activity-detail-modal__timestamps mono">
              <span>Created: {formatDateTime(detailActivity.created_at)}</span>
              <span>Updated: {formatDateTime(detailActivity.updated_at)}</span>
            </div>
          </div>
        )}
      </Modal>

      <ActivityFormModal
        open={activityModalOpen}
        onClose={() => setActivityModalOpen(false)}
        project={project}
        activity={editingActivity}
        onSaved={async (saved, wasEdit) => {
          setNotice(
            wasEdit
              ? `Updated activity "${saved.name}".`
              : `Created activity "${saved.name}".`
          );
          await loadSchedule();
        }}
      />

      <MilestoneFormModal
        open={milestoneModalOpen}
        onClose={() => setMilestoneModalOpen(false)}
        project={project}
        milestone={editingMilestone}
        onSaved={async (saved, wasEdit) => {
          setNotice(
            wasEdit
              ? `Updated milestone "${saved.name}".`
              : `Created milestone "${saved.name}".`
          );
          await loadSchedule();
        }}
      />
    </div>
  );
}
