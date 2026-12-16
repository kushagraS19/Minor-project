import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  assignEngineerToProject,
  fetchAvailableSiteEngineers,
  fetchProjectAssignments,
  fetchProjectDetail,
  removeEngineerFromProject,
} from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { PinIcon, PlusIcon } from '../ui/Icons';
import { SelectInput, TextInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import { ProjectScheduleSection } from '../schedule/ProjectScheduleSection';
import { ProjectFormModal } from './ProjectFormModal';
import './ProjectDetailWorkspace.css';

function getStatusTone(status) {
  if (status === 'completed' || status === 'active' || status === 'in_progress') {
    return 'on_track';
  }
  if (status === 'at_risk') return 'at_risk';
  if (status === 'delayed') return 'delayed';
  return 'blueprint';
}

function formatDateTime(isoValue) {
  if (!isoValue) return '—';
  const dt = new Date(isoValue);
  if (Number.isNaN(dt.getTime())) return isoValue;
  return dt.toLocaleString();
}

export function ProjectDetailWorkspace() {
  const { projectId } = useParams();
  const location = useLocation();
  const { user, isAuthenticated } = useAuthSession();

  const [project, setProject] = useState(null);
  const [assignments, setAssignments] = useState([]);
  const [availableEngineers, setAvailableEngineers] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');

  const [engineerSearch, setEngineerSearch] = useState('');
  const [selectedEngineerId, setSelectedEngineerId] = useState('');
  const [assigning, setAssigning] = useState(false);
  const [removingId, setRemovingId] = useState(null);
  const [assignmentError, setAssignmentError] = useState('');
  const [assignmentNotice, setAssignmentNotice] = useState('');
  const [editModalOpen, setEditModalOpen] = useState(false);

  const isOwnerManager = Boolean(
    user?.role === 'project_manager' &&
      project &&
      Number(project.created_by_id) === Number(user.id)
  );

  const loadDetails = useCallback(async () => {
    if (!isAuthenticated || !projectId) return;
    setLoading(true);
    setLoadError('');
    try {
      const projData = await fetchProjectDetail(projectId);
      setProject(projData);

      if (
        user?.role === 'project_manager' &&
        Number(projData.created_by_id) === Number(user.id)
      ) {
        const [assignData, engList] = await Promise.all([
          fetchProjectAssignments(projectId),
          fetchAvailableSiteEngineers(),
        ]);
        setAssignments(Array.isArray(assignData) ? assignData : []);
        setAvailableEngineers(Array.isArray(engList) ? engList : []);
      } else {
        setAssignments([]);
        setAvailableEngineers([]);
      }
    } catch (error) {
      setLoadError(error.message || 'Unable to load project details.');
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, projectId, user?.role, user?.id]);

  useEffect(() => {
    loadDetails();
  }, [loadDetails]);

  useEffect(() => {
    if (project && location.hash === '#schedule') {
      document.getElementById('schedule')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, [project, location.hash]);

  const assignedIdSet = useMemo(
    () => new Set(assignments.map((item) => Number(item.engineer_id))),
    [assignments]
  );

  const unassignedEngineers = useMemo(() => {
    const q = engineerSearch.trim().toLowerCase();
    return availableEngineers.filter((eng) => {
      if (assignedIdSet.has(Number(eng.id))) return false;
      if (!q) return true;
      return (
        (eng.username || '').toLowerCase().includes(q) ||
        (eng.email || '').toLowerCase().includes(q)
      );
    });
  }, [availableEngineers, assignedIdSet, engineerSearch]);

  useEffect(() => {
    if (
      unassignedEngineers.length > 0 &&
      !unassignedEngineers.some((eng) => String(eng.id) === String(selectedEngineerId))
    ) {
      setSelectedEngineerId(String(unassignedEngineers[0].id));
    } else if (unassignedEngineers.length === 0) {
      setSelectedEngineerId('');
    }
  }, [unassignedEngineers, selectedEngineerId]);

  async function handleAssignEngineer(event) {
    event.preventDefault();
    setAssignmentError('');
    setAssignmentNotice('');

    if (!selectedEngineerId) {
      setAssignmentError('Select a site engineer to assign.');
      return;
    }

    setAssigning(true);
    try {
      await assignEngineerToProject(project.id, selectedEngineerId);
      const assignedEng = unassignedEngineers.find(
        (eng) => String(eng.id) === String(selectedEngineerId)
      );
      setAssignmentNotice(
        `Assigned ${assignedEng?.username || `Engineer #${selectedEngineerId}`} to ${project.name}.`
      );
      const refreshed = await fetchProjectAssignments(project.id);
      setAssignments(Array.isArray(refreshed) ? refreshed : []);
    } catch (error) {
      setAssignmentError(error.message || 'Could not assign site engineer.');
    } finally {
      setAssigning(false);
    }
  }

  async function handleRemoveAssignment(assignment) {
    setAssignmentError('');
    setAssignmentNotice('');
    setRemovingId(assignment.engineer_id);
    try {
      await removeEngineerFromProject(project.id, assignment.engineer_id);
      setAssignments((prev) =>
        prev.filter((item) => item.engineer_id !== assignment.engineer_id)
      );
      setAssignmentNotice(
        `Removed ${assignment.engineer?.username || `Engineer #${assignment.engineer_id}`} from project.`
      );
    } catch (error) {
      setAssignmentError(error.message || 'Could not remove engineer assignment.');
    } finally {
      setRemovingId(null);
    }
  }

  if (!isAuthenticated) {
    return (
      <Panel>
        <PanelHeader
          title="Project Details"
          subtitle="Sign in to inspect project specifications and site engineer assignments."
          actions={<Badge tone="blueprint">Auth Required</Badge>}
        />
        <PanelBody>
          <div className="projects-auth-gate">
            <p className="projects-auth-gate__copy">
              Your session is signed out. Sign in to view this project.
            </p>
            <div className="projects-auth-gate__actions">
              <Link to="/login">
                <Button variant="primary" size="sm">
                  Sign in
                </Button>
              </Link>
            </div>
          </div>
        </PanelBody>
      </Panel>
    );
  }

  if (loading && !project) {
    return (
      <Panel>
        <PanelHeader title="Project Details" subtitle="Loading project record..." />
        <PanelBody>
          <p className="projects-empty">Fetching project specifications and assignments...</p>
        </PanelBody>
      </Panel>
    );
  }

  if (loadError) {
    return (
      <Panel>
        <PanelHeader
          title="Project Unavailable"
          actions={
            <Link to="/app/projects">
              <Button variant="secondary" size="sm">
                Back to Projects
              </Button>
            </Link>
          }
        />
        <PanelBody>
          <div className="projects-banner projects-banner--error" role="alert">
            <span>{loadError}</span>
            <Button variant="secondary" size="sm" onClick={loadDetails}>
              Retry
            </Button>
          </div>
        </PanelBody>
      </Panel>
    );
  }

  if (!project) return null;

  const hasCoordinates =
    project.site_latitude !== null && project.site_longitude !== null;

  return (
    <div className="project-detail">
      <div className="project-detail__nav">
        <Link to="/app/projects" className="project-detail__back">
          &larr; All Projects
        </Link>
        {isOwnerManager ? (
          <a href="#schedule">
            <Button variant="primary" size="sm">
              Schedule Management
            </Button>
          </a>
        ) : user?.role === 'site_engineer' && (
          <Link to={`/app/evidence?projectId=${project.id}`}>
            <Button variant="primary" size="sm">
              Submit Evidence
            </Button>
          </Link>
        )}
      </div>

      <Panel>
        <PanelHeader
          title={project.name}
          subtitle={project.location || 'Construction site address not configured'}
          actions={
            <>
              <Badge tone={getStatusTone(project.status)}>{project.status}</Badge>
              {isOwnerManager && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setEditModalOpen(true)}
                >
                  <PinIcon size={13} />
                  <span>Edit Project & Site</span>
                </Button>
              )}
            </>
          }
        />
        <PanelBody>
          <div className="project-detail__meta-grid">
            <div className="project-detail__stat">
              <span className="project-card__label">Planned Schedule</span>
              <span className="project-card__value mono">
                {project.planned_start_date} to {project.planned_end_date}
              </span>
            </div>
            <div className="project-detail__stat">
              <span className="project-card__label">Geofence Radius</span>
              <span className="project-card__value mono">
                {project.geofence_radius_meters} m
              </span>
            </div>
            <div className="project-detail__stat">
              <span className="project-card__label">Site Pin Coordinates</span>
              <span className="project-card__value mono">
                {hasCoordinates
                  ? `${project.site_latitude.toFixed(6)}, ${project.site_longitude.toFixed(6)}`
                  : 'Unconfigured'}
              </span>
            </div>
            <div className="project-detail__stat">
              <span className="project-card__label">Last Updated</span>
              <span className="project-card__value mono">
                {formatDateTime(project.updated_at)}
              </span>
            </div>
          </div>

          <div className="project-detail__desc-box">
            <span className="project-card__label">Project Scope</span>
            <p className="project-detail__desc">
              {project.description || 'No project description recorded.'}
            </p>
          </div>
        </PanelBody>
      </Panel>

      <section id="schedule" aria-label="Schedule Management">
        <ProjectScheduleSection project={project} isOwnerManager={isOwnerManager} />
      </section>

      {isOwnerManager && (
      <Panel>
        <PanelHeader
          title="Assigned Site Engineers"
          subtitle={
            isOwnerManager
              ? 'Assign registered site engineers to grant upload access or remove existing assignments.'
              : 'Field engineers authorized to view schedules and submit evidence for this site.'
          }
          actions={<Badge tone="blueprint">{assignments.length} Assigned</Badge>}
        />
        <PanelBody>
          {assignmentNotice && (
            <div className="projects-banner projects-banner--ok" role="status">
              {assignmentNotice}
            </div>
          )}
          {assignmentError && (
            <div className="projects-banner projects-banner--error" role="alert">
              {assignmentError}
            </div>
          )}

          {isOwnerManager && (
            <form className="assign-engineer-form" onSubmit={handleAssignEngineer}>
              <div className="assign-engineer-form__fields">
                <TextInput
                  label="Filter Engineers"
                  placeholder="Search username or email..."
                  value={engineerSearch}
                  onChange={(event) => setEngineerSearch(event.target.value)}
                />
                <SelectInput
                  label="Select Site Engineer"
                  value={selectedEngineerId}
                  disabled={unassignedEngineers.length === 0 || assigning}
                  onChange={(event) => setSelectedEngineerId(event.target.value)}
                >
                  {unassignedEngineers.length === 0 ? (
                    <option value="">
                      {availableEngineers.length === 0
                        ? 'No registered site engineers found'
                        : 'All matching engineers already assigned'}
                    </option>
                  ) : (
                    unassignedEngineers.map((eng) => (
                      <option key={eng.id} value={eng.id}>
                        {eng.username} ({eng.email})
                      </option>
                    ))
                  )}
                </SelectInput>
              </div>
              <Button
                type="submit"
                variant="primary"
                size="sm"
                disabled={assigning || !selectedEngineerId}
              >
                <PlusIcon size={14} />
                <span>{assigning ? 'Assigning...' : 'Assign Engineer'}</span>
              </Button>
            </form>
          )}

          {assignments.length === 0 ? (
            <p className="projects-empty">
              No site engineers are assigned to this project yet.
            </p>
          ) : (
            <div className="assigned-engineers-list">
              {assignments.map((item) => (
                <article key={item.id} className="assigned-engineer-row">
                  <div className="assigned-engineer-row__info">
                    <strong className="assigned-engineer-row__name">
                      {item.engineer?.username || `Engineer #${item.engineer_id}`}
                    </strong>
                    <span className="assigned-engineer-row__email mono">
                      {item.engineer?.email || 'No email'}
                    </span>
                    <span className="assigned-engineer-row__date mono">
                      Assigned {formatDateTime(item.assigned_at)}
                    </span>
                  </div>
                  {isOwnerManager && (
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={removingId === item.engineer_id}
                      onClick={() => handleRemoveAssignment(item)}
                    >
                      {removingId === item.engineer_id ? 'Removing...' : 'Remove'}
                    </Button>
                  )}
                </article>
              ))}
            </div>
          )}
        </PanelBody>
      </Panel>
      )}

      <ProjectFormModal
        open={editModalOpen}
        onClose={() => setEditModalOpen(false)}
        project={project}
        onSaved={async () => {
          await loadDetails();
        }}
      />
    </div>
  );
}
