import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import { fetchProjectsForUser } from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { ArrowRightIcon, PinIcon, PlusIcon } from '../ui/Icons';
import { SelectInput, TextInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import { PROJECT_STATUS_OPTIONS, ProjectFormModal } from './ProjectFormModal';
import './ProjectsWorkspace.css';

function getStatusTone(status) {
  if (status === 'completed' || status === 'active' || status === 'in_progress') {
    return 'on_track';
  }
  if (status === 'at_risk') return 'at_risk';
  if (status === 'delayed') return 'delayed';
  return 'blueprint';
}

export function ProjectsWorkspace() {
  const navigate = useNavigate();
  const { user, isAuthenticated } = useAuthSession();
  const isManager = user?.role === 'project_manager';

  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  const [modalOpen, setModalOpen] = useState(false);
  const [editingProject, setEditingProject] = useState(null);
  const [statusNotice, setStatusNotice] = useState('');

  const loadProjects = useCallback(async () => {
    if (!isAuthenticated || !user?.role) return;
    setLoading(true);
    setLoadError('');
    try {
      const data = await fetchProjectsForUser(user.role);
      setProjects(Array.isArray(data) ? data : []);
    } catch (error) {
      setLoadError(error.message || 'Could not load projects.');
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, user?.role]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  function openCreateModal() {
    setEditingProject(null);
    setModalOpen(true);
  }

  function openEditModal(project) {
    setEditingProject(project);
    setModalOpen(true);
  }

  const availableStatuses = useMemo(() => {
    const known = new Set(PROJECT_STATUS_OPTIONS.map((opt) => opt.value));
    const extras = projects
      .map((item) => item.status)
      .filter((status) => status && !known.has(status));
    return [
      ...PROJECT_STATUS_OPTIONS,
      ...Array.from(new Set(extras)).map((status) => ({
        value: status,
        label: status,
      })),
    ];
  }, [projects]);

  const filteredProjects = useMemo(() => {
    const q = search.trim().toLowerCase();
    return projects.filter((item) => {
      const matchesStatus = statusFilter === 'all' || item.status === statusFilter;
      if (!matchesStatus) return false;
      if (!q) return true;
      return (
        (item.name || '').toLowerCase().includes(q) ||
        (item.location || '').toLowerCase().includes(q) ||
        (item.description || '').toLowerCase().includes(q)
      );
    });
  }, [projects, search, statusFilter]);

  if (!isAuthenticated) {
    return (
      <Panel>
        <PanelHeader
          title="Projects & Site Geofences"
          subtitle="Sign in as a Project Manager to manage projects, engineer assignments, and geofences, or as a Site Engineer to view assigned sites."
          actions={<Badge tone="blueprint">Auth Required</Badge>}
        />
        <PanelBody>
          <div className="projects-auth-gate">
            <p className="projects-auth-gate__copy">
              Your session is currently signed out. Sign in with your SiteSightAI account to
              load live projects from PostgreSQL.
            </p>
            <div className="projects-auth-gate__actions">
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
    <div className="projects-workspace">
      <Panel>
        <PanelHeader
          title={isManager ? 'Owned Projects & Site Geofences' : 'Assigned Construction Sites'}
          subtitle={
            isManager
              ? 'Manage project specifications, engineer assignments, and site geofence pins.'
              : 'Sites assigned to your field account and their configured geofence boundaries.'
          }
          actions={
            <>
              <Badge tone="on_track">
                {isManager ? 'Project Manager' : 'Site Engineer'}
              </Badge>
              {isManager && (
                <Button variant="primary" size="sm" onClick={openCreateModal}>
                  <PlusIcon size={14} />
                  <span>New Project</span>
                </Button>
              )}
            </>
          }
        />

        <PanelBody>
          {statusNotice && (
            <div className="projects-banner projects-banner--ok" role="status">
              {statusNotice}
            </div>
          )}

          {loadError && (
            <div className="projects-banner projects-banner--error" role="alert">
              <span>{loadError}</span>
              <Button variant="secondary" size="sm" onClick={loadProjects}>
                Retry
              </Button>
            </div>
          )}

          <div className="projects-toolbar">
            <TextInput
              aria-label="Search projects"
              placeholder="Search project, site address, or scope..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <SelectInput
              aria-label="Filter projects by status"
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="all">All statuses</option>
              {availableStatuses.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </SelectInput>
          </div>

          {loading ? (
            <p className="projects-empty">Loading project records...</p>
          ) : filteredProjects.length === 0 ? (
            <div className="projects-empty">
              <p>
                {projects.length === 0
                  ? isManager
                    ? 'No projects created yet. Create a project and configure its site pin and team.'
                    : 'No projects are assigned to your account yet.'
                  : 'No projects match the current search and status filter.'}
              </p>
            </div>
          ) : (
            <div className="projects-grid">
              {filteredProjects.map((project) => {
                const hasCoordinates =
                  project.site_latitude !== null && project.site_longitude !== null;
                return (
                  <article key={project.id} className="project-card">
                    <div className="project-card__top">
                      <div>
                        <Link
                          to={`/app/projects/${project.id}`}
                          className="project-card__title-link"
                        >
                          <h3 className="project-card__title">{project.name}</h3>
                        </Link>
                        <p className="project-card__address">
                          {project.location || 'Site address not set'}
                        </p>
                      </div>
                      <Badge tone={getStatusTone(project.status)}>{project.status}</Badge>
                    </div>

                    <div className="project-card__meta">
                      <div>
                        <span className="project-card__label">Geofence Radius</span>
                        <span className="project-card__value mono">
                          {project.geofence_radius_meters} m
                        </span>
                      </div>
                      <div>
                        <span className="project-card__label">Site Pin</span>
                        <span className="project-card__value mono">
                          {hasCoordinates
                            ? `${project.site_latitude.toFixed(5)}, ${project.site_longitude.toFixed(5)}`
                            : 'Unconfigured'}
                        </span>
                      </div>
                    </div>

                    <div className="project-card__footer">
                      <span className="project-card__window mono">
                        {project.planned_start_date} to {project.planned_end_date}
                      </span>
                      <div className="project-card__actions">
                        <Link to={`/app/projects/${project.id}`}>
                          <Button variant="secondary" size="sm">
                            <span>Details</span>
                            <ArrowRightIcon size={13} />
                          </Button>
                        </Link>
                        {isManager ? (
                          <>
                            <Link to={`/app/schedule?projectId=${project.id}`}>
                              <Button variant="primary" size="sm">
                                Schedule Management
                              </Button>
                            </Link>
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => openEditModal(project)}
                            >
                              <PinIcon size={13} />
                              <span>Edit</span>
                            </Button>
                          </>
                        ) : (
                          <>
                            <Link to={`/app/projects/${project.id}#schedule`}>
                              <Button variant="secondary" size="sm">
                                Schedule
                              </Button>
                            </Link>
                            <Link to={`/app/evidence?projectId=${project.id}`}>
                              <Button variant="primary" size="sm">
                                Submit Evidence
                              </Button>
                            </Link>
                          </>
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

      <ProjectFormModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        project={editingProject}
        onSaved={async (saved, wasEdit, meta = {}) => {
          if (!wasEdit && meta.uploadedSchedule) {
            navigate(`/app/schedule?projectId=${saved.id}`);
            return;
          }
          setStatusNotice(
            meta.scheduleUploadError
              ? `Created "${saved.name}", but schedule upload failed: ${meta.scheduleUploadError}`
              : wasEdit
                ? `Updated "${saved.name}" (${saved.geofence_radius_meters}m geofence).`
                : `Created "${saved.name}" with a ${saved.geofence_radius_meters}m site geofence.`
          );
          await loadProjects();
        }}
      />
    </div>
  );
}
