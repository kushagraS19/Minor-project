import { CheckShieldIcon } from './ui/Icons';
import './CapabilitiesSection.css';

const PLATFORM_MODULES = [
  {
    code: '01',
    title: 'Schedule & Milestone Control',
    description:
      'Maintain planned start/end windows and milestone targets per project, with linear expected-progress baselines ready for schedule-vs-actual variance checks.',
  },
  {
    code: '02',
    title: 'Geofenced Evidence Vault',
    description:
      'Collect construction photos and videos tied directly to project activities, verified against the project centroid using Haversine geofence thresholds.',
  },
  {
    code: '03',
    title: 'Deterministic Progress Engine',
    description:
      'Convert structural component observations into weighted RCC progress estimates, flagging insufficient coverage instead of fabricating building percentages.',
  },
  {
    code: '04',
    title: 'Grounded Delay Diagnostics',
    description:
      'Classify activities deterministically as On Track, At Risk, Delayed, or Not Yet Due, paired with traceable explanations citing actual project records.',
  },
];

const ROLE_WORKFLOWS = [
  {
    role: 'Project Manager',
    tag: 'Planning & Oversight',
    summary:
      'Owns project setup, schedule baselines, engineer assignments, progress sign-off, and delay governance.',
    actions: [
      'Create construction projects and configure site GPS geofence boundaries.',
      'Build activity schedules, planned windows, and project completion milestones.',
      'Assign or remove site engineers and review submitted evidence verification status.',
      'Confirm authoritative progress percentages without losing AI inspection history.',
      'Trigger rule-based delay assessments and review grounded diagnostic explanations.',
    ],
  },
  {
    role: 'Site Engineer',
    tag: 'Field Capture & Evidence',
    summary:
      'Operates within assigned projects to document physical site progress with verifiable media and metadata.',
    actions: [
      'View assigned projects, activity schedules, and upcoming project milestones.',
      'Upload timestamped construction photos and inspection videos linked to activities.',
      'Submit capture GPS coordinates for automated geofence distance validation.',
      'Request vision analysis runs and inspect component-level progress diagnostics.',
      'Review historical progress records and project delay status without altering schedules.',
    ],
  },
];

export function CapabilitiesSection() {
  return (
    <>
      <section id="capabilities" className="capabilities-section">
        <div className="container">
          <div className="section-intro">
            <div className="eyebrow">
              <span className="eyebrow-dot" />
              <span>Platform Capabilities</span>
            </div>
            <h2 className="serif-heading section-title">
              Built for auditability from site photo to delay sign-off.
            </h2>
          </div>

          <div className="capabilities-grid">
            {PLATFORM_MODULES.map((mod) => (
              <article key={mod.code} className="capability-cell">
                <span className="mono capability-cell__code">{mod.code}</span>
                <h3 className="capability-cell__title">{mod.title}</h3>
                <p className="capability-cell__desc">{mod.description}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section id="roles" className="roles-section">
        <div className="container">
          <div className="section-intro">
            <div className="eyebrow">
              <span className="eyebrow-dot" />
              <span>Role-Based Operations</span>
            </div>
            <h2 className="serif-heading section-title">
              Clear separation between field capture and schedule authority.
            </h2>
            <p className="section-subtitle">
              Every project enforces strict backend role boundaries between project
              managers and assigned site engineers.
            </p>
          </div>

          <div className="roles-grid">
            {ROLE_WORKFLOWS.map((item) => (
              <article key={item.role} className="panel role-panel">
                <div className="role-panel__head">
                  <div>
                    <span className="mono role-panel__tag">{item.tag}</span>
                    <h3 className="serif-heading role-panel__title">{item.role}</h3>
                  </div>
                  <span className="status-badge status-badge--blueprint">RBAC Enforced</span>
                </div>

                <p className="role-panel__summary">{item.summary}</p>

                <ul className="role-panel__list">
                  {item.actions.map((action) => (
                    <li key={action}>
                      <CheckShieldIcon size={15} />
                      <span>{action}</span>
                    </li>
                  ))}
                </ul>
              </article>
            ))}
          </div>
        </div>
      </section>
    </>
  );
}
