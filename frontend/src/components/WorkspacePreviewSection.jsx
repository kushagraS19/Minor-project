import { useState } from 'react';
import { SAMPLE_PROJECTS } from '../data/sampleProjects';
import { PinIcon } from './ui/Icons';
import './WorkspacePreviewSection.css';

export function WorkspacePreviewSection() {
  const [selectedProjectId, setSelectedProjectId] = useState(SAMPLE_PROJECTS[0].id);
  const project =
    SAMPLE_PROJECTS.find((item) => item.id === selectedProjectId) || SAMPLE_PROJECTS[0];

  const [selectedActivityId, setSelectedActivityId] = useState(project.activities[1].id);
  const selectedActivity =
    project.activities.find((act) => act.id === selectedActivityId) || project.activities[0];

  function handleSelectProject(projectId) {
    const nextProject = SAMPLE_PROJECTS.find((item) => item.id === projectId);
    setSelectedProjectId(projectId);
    if (nextProject && nextProject.activities.length > 0) {
      setSelectedActivityId(nextProject.activities[0].id);
    }
  }

  return (
    <section id="workspace" className="workspace-section">
      <div className="container">
        <div className="section-intro">
          <div className="eyebrow">
            <span className="eyebrow-dot" />
            <span>Interactive Product Overview</span>
          </div>
          <h2 className="serif-heading section-title">
            Track schedule baselines, site evidence, and delay causes in one table.
          </h2>
          <p className="section-subtitle">
            Inspect how SiteSightAI organizes active construction projects. Select a
            project or activity row below to view verified evidence, component progress
            weights, and schedule variance diagnostics.
          </p>
        </div>

        <div className="panel workspace-shell">
          {/* Top Project Toolbar */}
          <div className="workspace-toolbar">
            <div className="workspace-tabs" role="tablist" aria-label="Sample projects">
              {SAMPLE_PROJECTS.map((item) => {
                const active = item.id === project.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    className={`workspace-tab ${active ? 'workspace-tab--active' : ''}`}
                    onClick={() => handleSelectProject(item.id)}
                  >
                    <span className="mono workspace-tab__id">{item.id}</span>
                    <span>{item.name}</span>
                  </button>
                );
              })}
            </div>

            <div className="workspace-meta mono">
              <span>{project.location}</span>
              <span className="workspace-meta__sep">/</span>
              <span>Geofence: {project.geofenceRadius}</span>
            </div>
          </div>

          {/* Summary Metrics & Milestones Strip */}
          <div className="workspace-summary">
            <div className="workspace-summary__stats">
              <div className="summary-stat">
                <span className="summary-stat__label mono">Expected Schedule</span>
                <span className="summary-stat__value tabular">{project.overallExpected}%</span>
              </div>
              <div className="summary-stat">
                <span className="summary-stat__label mono">Authoritative Actual</span>
                <span className="summary-stat__value tabular">{project.overallActual}%</span>
              </div>
              <div className="summary-stat">
                <span className="summary-stat__label mono">Project Manager</span>
                <span className="summary-stat__value">{project.manager}</span>
              </div>
              <div className="summary-stat">
                <span className="summary-stat__label mono">Assigned Engineers</span>
                <span className="summary-stat__value tabular">
                  {project.engineersAssigned} active
                </span>
              </div>
            </div>

            <div className="workspace-milestones">
              <span className="workspace-milestones__label mono">Key Milestones</span>
              <div className="workspace-milestones__list">
                {project.milestones.map((ms) => (
                  <div key={ms.label} className="milestone-chip">
                    <span
                      className={`milestone-dot milestone-dot--${ms.status}`}
                      aria-hidden="true"
                    />
                    <span className="milestone-chip__name">{ms.label}</span>
                    <span className="mono milestone-chip__date">{ms.date}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Main Split: Activity Table + Inspection Drawer */}
          <div className="workspace-body">
            <div className="workspace-table-wrap">
              <table className="activity-table">
                <thead>
                  <tr>
                    <th>Activity</th>
                    <th>Expected vs Actual</th>
                    <th>Progress Authority</th>
                    <th>Delay Status</th>
                    <th className="num-col">Variance</th>
                  </tr>
                </thead>
                <tbody>
                  {project.activities.map((activity) => {
                    const isSelected = activity.id === selectedActivity.id;
                    return (
                      <tr
                        key={activity.id}
                        className={isSelected ? 'activity-row--selected' : ''}
                        onClick={() => setSelectedActivityId(activity.id)}
                      >
                        <td>
                          <div className="activity-cell__name">{activity.name}</div>
                          <div className="activity-cell__meta mono">
                            {activity.id} · {activity.dates}
                          </div>
                        </td>
                        <td>
                          <div className="progress-pair">
                            <div className="progress-pair__numbers mono">
                              <span>Exp {activity.expected}%</span>
                              <strong>Act {activity.actual}%</strong>
                            </div>
                            <div className="progress-track" aria-hidden="true">
                              <div
                                className="progress-track__expected"
                                style={{ width: `${activity.expected}%` }}
                              />
                              <div
                                className={`progress-track__actual progress-track__actual--${activity.delayStatus}`}
                                style={{ width: `${activity.actual}%` }}
                              />
                            </div>
                          </div>
                        </td>
                        <td>
                          <span className={`status-badge status-badge--${activity.authorityTone}`}>
                            {activity.authority}
                          </span>
                        </td>
                        <td>
                          <span className={`status-badge status-badge--${activity.delayStatus}`}>
                            {activity.delayLabel}
                          </span>
                        </td>
                        <td className="num-col mono">
                          {activity.varianceDays > 0 ? `+${activity.varianceDays}d` : '0d'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="activity-mobile-list" role="list" aria-label="Project activities">
              {project.activities.map((activity) => {
                const isSelected = activity.id === selectedActivity.id;
                return (
                  <button
                    key={activity.id}
                    type="button"
                    role="listitem"
                    aria-pressed={isSelected}
                    className={`activity-mobile-item ${
                      isSelected ? 'activity-mobile-item--selected' : ''
                    }`}
                    onClick={() => setSelectedActivityId(activity.id)}
                  >
                    <div className="activity-mobile-item__name">{activity.name}</div>

                    <div className="activity-mobile-item__top">
                      <span className="mono activity-mobile-item__id">
                        {activity.id} · {activity.dates}
                      </span>
                      <div className="activity-mobile-item__signals">
                        <span className={`status-badge status-badge--${activity.delayStatus}`}>
                          {activity.delayLabel}
                        </span>
                        <span className="mono activity-mobile-item__var">
                          {activity.varianceDays > 0 ? `+${activity.varianceDays}d` : '0d'}
                        </span>
                      </div>
                    </div>

                    <div className="activity-mobile-item__bottom">
                      <div className="activity-mobile-item__progress-grid mono">
                        <div className="activity-mobile-item__metric">
                          <span className="activity-mobile-item__metric-label">Expected</span>
                          <span className="activity-mobile-item__metric-val tabular">
                            {activity.expected}%
                          </span>
                        </div>
                        <div className="activity-mobile-item__metric">
                          <span className="activity-mobile-item__metric-label">Actual</span>
                          <strong className="activity-mobile-item__metric-val tabular">
                            {activity.actual}%
                          </strong>
                        </div>
                      </div>
                      <span className={`status-badge status-badge--${activity.authorityTone}`}>
                        {activity.authority}
                      </span>
                    </div>

                    <div className="progress-track" aria-hidden="true">
                      <div
                        className="progress-track__expected"
                        style={{ width: `${activity.expected}%` }}
                      />
                      <div
                        className={`progress-track__actual progress-track__actual--${activity.delayStatus}`}
                        style={{ width: `${activity.actual}%` }}
                      />
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Right Inspection Rail */}
            <aside className="workspace-inspector" aria-label="Selected activity diagnostics">
              <div className="inspector-head">
                <div>
                  <span className="mono inspector-head__id">{selectedActivity.id}</span>
                  <h3 className="inspector-head__title">{selectedActivity.name}</h3>
                </div>
                <span className={`status-badge status-badge--${selectedActivity.delayStatus}`}>
                  {selectedActivity.delayLabel}
                </span>
              </div>

              <div className="inspector-evidence">
                <div className="inspector-evidence__photo-wrap">
                  <img
                    src={selectedActivity.evidence.photo}
                    alt={`Field evidence for ${selectedActivity.name}`}
                    className="inspector-evidence__photo"
                  />
                </div>
                <div className="inspector-evidence__meta">
                  <div className="mono inspector-evidence__file">
                    {selectedActivity.evidence.filename}
                  </div>
                  <div className="inspector-evidence__sub">
                    {selectedActivity.evidence.engineer} · {selectedActivity.evidence.capturedAt}
                  </div>
                  <span
                    className={`status-badge status-badge--${selectedActivity.evidence.gpsTone}`}
                  >
                    <PinIcon size={11} />
                    {selectedActivity.evidence.gpsStatus}
                  </span>
                </div>
              </div>

              <div className="inspector-block">
                <div className="inspector-block__header">
                  <span className="mono">Progress Aggregation</span>
                  <span className="mono inspector-block__coverage">
                    {selectedActivity.aggregation.coverage}
                  </span>
                </div>
                <p className="inspector-block__text">{selectedActivity.aggregation.summary}</p>
                <ul className="component-list">
                  {selectedActivity.aggregation.components.map((comp) => (
                    <li key={comp.name} className="component-list__row">
                      <span>{comp.name}</span>
                      <span className="mono component-list__weight">wt {comp.weight}</span>
                      <span className="mono component-list__status">{comp.status}</span>
                      <strong className="mono">{comp.pct}</strong>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="inspector-block inspector-block--explanation">
                <div className="inspector-block__header">
                  <span className="mono">Delay Assessment Context</span>
                </div>
                <p className="inspector-block__text">{selectedActivity.explanation}</p>
              </div>
            </aside>
          </div>
        </div>
      </div>
    </section>
  );
}
