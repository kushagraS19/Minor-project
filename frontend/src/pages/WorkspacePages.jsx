import { ProjectManagerDashboard } from '../components/dashboard/ProjectManagerDashboard';
import { EvidenceWorkspace } from '../components/evidence/EvidenceWorkspace';
import { ProjectDetailWorkspace } from '../components/projects/ProjectDetailWorkspace';
import { ProjectsWorkspace } from '../components/projects/ProjectsWorkspace';
import { WorkspaceModuleView } from './WorkspaceModuleView';

export function OverviewPage() {
  return <ProjectManagerDashboard />;
}

export function ProjectsPage() {
  return <ProjectsWorkspace />;
}

export function ProjectDetailPage() {
  return <ProjectDetailWorkspace />;
}

export function EvidencePage() {
  return <EvidenceWorkspace />;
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
