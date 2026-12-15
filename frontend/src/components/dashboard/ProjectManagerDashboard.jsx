import { useState } from 'react';
import { Link } from 'react-router-dom';
import { PM_DASHBOARD_SAMPLE } from '../../data/managerDashboardSample';
import { Badge } from '../ui/Badge';
import { ArrowRightIcon, PinIcon } from '../ui/Icons';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import './ProjectManagerDashboard.css';

const PROJECT_FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'on_track', label: 'On Track' },
  { key: 'at_risk', label: 'At Risk' },
  { key: 'delayed', label: 'Delayed' },
];

export function ProjectManagerDashboard() {
  const [statusFilter, setStatusFilter] = useState('all');

  const visibleProjects =
    statusFilter === 'all'
      ? PM_DASHBOARD_SAMPLE.projects
      : PM_DASHBOARD_SAMPLE.projects.filter((proj) => proj.status === statusFilter);

  return (
    <div className="pm-dash">
      {/* Compact Role Header Strip */}
      <div className="pm-dash__intro">
        <div className="pm-dash__role">
          <div className="eyebrow">
            <span className="eyebrow-dot" />
            <span>Project Manager Dashboard</span>
          </div>
          <Badge tone="blueprint">Sample Data</Badge>
        </div>
        <Link to="/app/projects" className="pm-dash__action-link mono">
          <span>Manage Projects</span>
          <ArrowRightIcon size={13} />
        </Link>
      </div>

      {/* 1. Summary Metrics (2-column compact grid on mobile) */}
      <section aria-label="Project summary metrics" className="pm-dash__metrics">
        {PM_DASHBOARD_SAMPLE.summaryMetrics.map((metric) => (
          <article key={metric.key} className="panel pm-metric-card">
            <div className="pm-metric-card__top">
              <span className="pm-metric-card__label mono">{metric.label}</span>
              <span className={`pm-metric-dot pm-metric-dot--${metric.tone}`} aria-hidden="true" />
            </div>
            <div className="pm-metric-card__bottom">
              <strong className="pm-metric-card__value tabular">{metric.value}</strong>
              <span className="pm-metric-card__meta mono">{metric.meta}</span>
            </div>
          </article>
        ))}
      </section>

      {/* Main Split Grid: Project Overview + Delay Alerts */}
      <div className="pm-dash__split">
        {/* 2. Project Overview */}
        <Panel>
          <PanelHeader
            title="Project Overview"
            subtitle="Progress and expected completion across managed sites."
            actions={
              <div className="pm-filter-strip" role="tablist" aria-label="Filter projects by status">
                {PROJECT_FILTERS.map((filter) => {
                  const active = statusFilter === filter.key;
                  return (
                    <button
                      key={filter.key}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      className={`pm-filter-chip ${active ? 'pm-filter-chip--active' : ''}`}
                      onClick={() => setStatusFilter(filter.key)}
                    >
                      {filter.label}
                    </button>
                  );
                })}
              </div>
            }
          />
          <div className="pm-list">
            {visibleProjects.map((project) => (
              <Link key={project.id} to="/app/projects" className="pm-project-row">
                <div className="pm-project-row__head">
                  <span className="pm-project-row__name">{project.name}</span>
                  <Badge tone={project.status}>{project.statusLabel}</Badge>
                </div>

                <div className="pm-project-row__meta mono">
                  <span>{project.location}</span>
                  <span>Due {project.expectedCompletion}</span>
                </div>

                <div className="pm-project-row__progress">
                  <div className="pm-progress-track" aria-hidden="true">
                    <div
                      className={`pm-progress-fill pm-progress-fill--${project.status}`}
                      style={{ width: `${project.progress}%` }}
                    />
                  </div>
                  <strong className="pm-project-row__pct mono tabular">
                    {project.progress}%
                  </strong>
                </div>
              </Link>
            ))}
          </div>
        </Panel>

        {/* 5. Delay Alerts */}
        <Panel>
          <PanelHeader
            title="Delay Alerts"
            subtitle="Active schedule variance requiring manager review."
            actions={
              <Link to="/app/delays" className="pm-panel-link mono">
                <span>All Delays</span>
                <ArrowRightIcon size={12} />
              </Link>
            }
          />
          <div className="pm-list">
            {PM_DASHBOARD_SAMPLE.delayAlerts.map((alert) => (
              <Link
                key={alert.id}
                to="/app/delays"
                className={`pm-alert-row pm-alert-row--${alert.status}`}
              >
                <div className="pm-alert-row__top">
                  <span className="pm-alert-row__project mono">{alert.project}</span>
                  <Badge tone={alert.status}>{alert.statusLabel}</Badge>
                </div>
                <div className="pm-alert-row__activity">{alert.activity}</div>
                <div className="pm-alert-row__bottom mono">
                  <strong className="pm-alert-row__duration">{alert.duration}</strong>
                  <span>{alert.gapNote}</span>
                </div>
              </Link>
            ))}
          </div>
        </Panel>
      </div>

      {/* 4. Recent Evidence (small responsive 2-column thumbnail grid on phones) */}
      <Panel>
        <PanelHeader
          title="Recent Evidence"
          subtitle="Latest site photos and geofence verification results."
          actions={
            <Link to="/app/evidence" className="pm-panel-link mono">
              <span>Evidence Vault</span>
              <ArrowRightIcon size={12} />
            </Link>
          }
        />
        <PanelBody>
          <div className="pm-evidence-grid">
            {PM_DASHBOARD_SAMPLE.recentEvidence.map((item) => (
              <Link key={item.id} to="/app/evidence" className="pm-evidence-card">
                <div className="pm-evidence-card__thumb-wrap">
                  <img
                    src={item.thumbnail}
                    alt={`${item.project} — ${item.activity}`}
                    className="pm-evidence-card__thumb"
                  />
                </div>
                <div className="pm-evidence-card__body">
                  <div className="pm-evidence-card__project">{item.project}</div>
                  <div className="pm-evidence-card__activity">{item.activity}</div>
                  <div className="pm-evidence-card__meta mono">
                    <span>{item.engineer}</span>
                    <span>{item.submittedAt}</span>
                  </div>
                  <Badge tone={item.gpsTone} className="pm-evidence-card__badge">
                    <PinIcon size={10} />
                    <span>{item.gpsStatus}</span>
                  </Badge>
                </div>
              </Link>
            ))}
          </div>
        </PanelBody>
      </Panel>

      {/* Bottom Split: Upcoming Milestones + Recent Activity */}
      <div className="pm-dash__split">
        {/* 3. Upcoming Milestones */}
        <Panel>
          <PanelHeader
            title="Upcoming Milestones"
            subtitle="Target completion checkpoints across active projects."
          />
          <div className="pm-list">
            {PM_DASHBOARD_SAMPLE.milestones.map((ms) => (
              <div key={ms.id} className="pm-milestone-row">
                <div className="pm-milestone-row__top">
                  <span className="pm-milestone-row__name">{ms.name}</span>
                  <Badge tone={ms.status}>{ms.statusLabel}</Badge>
                </div>
                <div className="pm-milestone-row__meta mono">
                  <span>{ms.project}</span>
                  <span>Due {ms.dueDate}</span>
                </div>
              </div>
            ))}
          </div>
        </Panel>

        {/* 6. Recent Activity */}
        <Panel>
          <PanelHeader
            title="Recent Activity"
            subtitle="Latest schedule, evidence, and analysis events."
          />
          <div className="pm-list">
            {PM_DASHBOARD_SAMPLE.recentActivity.map((event) => (
              <div key={event.id} className="pm-event-row">
                <div className="pm-event-row__summary">{event.summary}</div>
                <div className="pm-event-row__meta mono">
                  <div className="pm-event-row__left">
                    <span className="pm-event-row__code">{event.projectCode}</span>
                    <span>{event.actor}</span>
                  </div>
                  <span>{event.time}</span>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}
