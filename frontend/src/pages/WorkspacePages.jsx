import { Link } from 'react-router-dom';
import { Badge } from '../components/ui/Badge';
import { ArrowRightIcon } from '../components/ui/Icons';
import { Panel, PanelBody, PanelHeader } from '../components/ui/Panel';
import { APP_NAV_ITEMS } from '../config/appNavigation';
import { WorkspaceModuleView } from './WorkspaceModuleView';

export function OverviewPage() {
  const modules = APP_NAV_ITEMS.filter((item) => item.path !== '/app');

  return (
    <div className="module-view">
      <Panel>
        <PanelHeader
          title="Workspace Foundation"
          subtitle="Application shell ready for authentication and SiteSightAI backend integration."
          actions={<Badge tone="blueprint">Frontend Shell Only</Badge>}
        />
        <PanelBody>
          <div className="overview-grid">
            {modules.map((item) => {
              const IconComponent = item.icon;
              return (
                <article key={item.path} className="overview-module-card">
                  <div>
                    <div className="overview-module-card__head">
                      <h3 className="overview-module-card__title">{item.label}</h3>
                      <IconComponent size={16} />
                    </div>
                    <p className="overview-module-card__desc">{item.description}</p>
                  </div>
                  <Link to={item.path} className="overview-module-card__link">
                    <span>Open {item.label}</span>
                    <ArrowRightIcon size={13} />
                  </Link>
                </article>
              );
            })}
          </div>
        </PanelBody>
      </Panel>
    </div>
  );
}

export function ProjectsPage() {
  return (
    <WorkspaceModuleView
      title="Projects Directory"
      subtitle="Owned construction projects and assigned field workspaces."
      actionLabel="New Project"
      filterPlaceholder="Search project name or site location..."
      columns={[
        { key: 'name', label: 'Project Name' },
        { key: 'location', label: 'Site Location' },
        { key: 'window', label: 'Planned Window' },
        { key: 'status', label: 'Status' },
        { key: 'geofence', label: 'Geofence', align: 'right' },
      ]}
      emptyTitle="No projects loaded"
      emptyDescription="Project records from /api/projects will populate here once authentication and backend requests are wired."
      modalTitle="Create Project (Preview)"
      modalFields={[
        { name: 'name', label: 'Project Name', placeholder: 'e.g. Northgate Block C' },
        { name: 'location', label: 'Location', placeholder: 'City or site address' },
        { name: 'planned_start_date', label: 'Planned Start Date', type: 'date' },
        { name: 'planned_end_date', label: 'Planned End Date', type: 'date' },
      ]}
    />
  );
}

export function EvidencePage() {
  return (
    <WorkspaceModuleView
      title="Construction Evidence"
      subtitle="Submitted site photos, inspection videos, and Haversine GPS verification status."
      actionLabel="Upload Evidence"
      filterPlaceholder="Search filename or activity..."
      columns={[
        { key: 'original_filename', label: 'Media File' },
        { key: 'activity', label: 'Activity' },
        { key: 'media_type', label: 'Type' },
        { key: 'location_verification_status', label: 'GPS Status' },
        { key: 'captured_at', label: 'Captured At', align: 'right' },
      ]}
      emptyTitle="No evidence submissions loaded"
      emptyDescription="Site evidence items from /api/projects/{id}/evidence will appear here after backend connection."
      modalTitle="Upload Site Evidence (Preview)"
      modalFields={[
        { name: 'activity', label: 'Activity', type: 'select', placeholder: 'Select activity' },
        { name: 'captured_at', label: 'Captured Timestamp', type: 'datetime-local' },
        { name: 'coordinates', label: 'GPS Coordinates', placeholder: 'Latitude, Longitude' },
      ]}
    />
  );
}

export function AnalysisPage() {
  return (
    <WorkspaceModuleView
      title="AI Vision Analysis"
      subtitle="Queued and completed vision inspection jobs with structured RCC component observations."
      actionLabel="Request Analysis"
      filterPlaceholder="Filter by evidence or provider..."
      columns={[
        { key: 'id', label: 'Job ID' },
        { key: 'evidence', label: 'Evidence' },
        { key: 'observed_stage', label: 'Observed Stage' },
        { key: 'status', label: 'Job Status' },
        { key: 'confidence', label: 'Confidence', align: 'right' },
      ]}
      emptyTitle="No analysis jobs loaded"
      emptyDescription="Vision jobs and structured AnalysisResult records will appear here once connected to /analysis-jobs and /analysis-results."
      modalTitle="Request Vision Analysis (Preview)"
      modalFields={[
        { name: 'evidence_id', label: 'Evidence Record', type: 'select', placeholder: 'Select uploaded media' },
      ]}
    />
  );
}

export function ProgressPage() {
  return (
    <WorkspaceModuleView
      title="Activity Progress"
      subtitle="Deterministic component aggregation estimates alongside manager-confirmed progress snapshots."
      actionLabel="Confirm Progress"
      filterPlaceholder="Search activity or source authority..."
      columns={[
        { key: 'activity', label: 'Activity' },
        { key: 'source', label: 'Authority Source' },
        { key: 'progress_percentage', label: 'Progress %', align: 'right' },
        { key: 'confidence_score', label: 'Confidence', align: 'right' },
        { key: 'recorded_at', label: 'Recorded At', align: 'right' },
      ]}
      emptyTitle="No progress records loaded"
      emptyDescription="Historical AI estimates and manager confirmations from /progress will populate here."
      modalTitle="Manual Progress Confirmation (Preview)"
      modalFields={[
        { name: 'activity', label: 'Activity', type: 'select', placeholder: 'Select activity' },
        { name: 'progress_percentage', label: 'Confirmed Progress (%)', type: 'number', placeholder: '0 - 100' },
        { name: 'notes', label: 'Inspection Notes', placeholder: 'Optional verification notes' },
      ]}
    />
  );
}

export function DelaysPage() {
  return (
    <WorkspaceModuleView
      title="Delay Analysis"
      subtitle="Rule-based schedule variance assessments and RAG-grounded diagnostic explanations."
      actionLabel="Evaluate Delays"
      filterPlaceholder="Filter by activity or delay status..."
      columns={[
        { key: 'activity', label: 'Activity' },
        { key: 'expected_vs_actual', label: 'Expected / Actual' },
        { key: 'status', label: 'Delay Status' },
        { key: 'variance_days', label: 'Variance', align: 'right' },
        { key: 'assessed_at', label: 'Assessed At', align: 'right' },
      ]}
      emptyTitle="No delay assessments loaded"
      emptyDescription="Rule-based evaluations from /delay-assessments and grounded explanations will appear here once connected."
      modalTitle="Evaluate Project Delays (Preview)"
      modalFields={[
        { name: 'project', label: 'Project', type: 'select', placeholder: 'Select project' },
        { name: 'evaluation_date', label: 'Evaluation Date', type: 'date' },
      ]}
    />
  );
}

export function ReportsPage() {
  return (
    <WorkspaceModuleView
      title="Project Reports"
      subtitle="Consolidated schedule, evidence verification, progress authority, and delay audit views."
      filterPlaceholder="Search report scope..."
      columns={[
        { key: 'project', label: 'Project' },
        { key: 'scope', label: 'Report Scope' },
        { key: 'status', label: 'Availability' },
        { key: 'updated_at', label: 'Last Synced', align: 'right' },
      ]}
      emptyTitle="No generated reports"
      emptyDescription="Reporting endpoints will populate project-wide summaries once backend integration is connected."
    />
  );
}
