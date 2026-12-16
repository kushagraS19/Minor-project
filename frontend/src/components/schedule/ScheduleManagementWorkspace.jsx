import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import { fetchProjectsForUser } from '../../services/apiClient';
import { Button } from '../ui/Button';
import { SelectInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import { ProjectScheduleSection } from './ProjectScheduleSection';

export function ScheduleManagementWorkspace() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { user, isAuthenticated } = useAuthSession();
  const isManager = user?.role === 'project_manager';

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState(
    searchParams.get('projectId') || ''
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const loadProjects = useCallback(async () => {
    if (!isAuthenticated || !isManager) return;
    setLoading(true);
    setError('');
    try {
      const list = await fetchProjectsForUser(user.role);
      const normalized = Array.isArray(list) ? list : [];
      setProjects(normalized);
      if (normalized.length > 0) {
        const paramId = searchParams.get('projectId');
        const nextId =
          paramId && normalized.some((p) => String(p.id) === String(paramId))
            ? String(paramId)
            : selectedProjectId &&
                normalized.some((p) => String(p.id) === String(selectedProjectId))
              ? String(selectedProjectId)
              : String(normalized[0].id);
        setSelectedProjectId(nextId);
      } else {
        setSelectedProjectId('');
      }
    } catch (err) {
      setError(err.message || 'Unable to load your projects.');
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, isManager, user?.role, searchParams, selectedProjectId]);

  useEffect(() => {
    loadProjects();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated, isManager, user?.role]);

  const selectedProject = useMemo(
    () => projects.find((p) => String(p.id) === String(selectedProjectId)) || null,
    [projects, selectedProjectId]
  );

  function handleSelectProject(nextId) {
    setSelectedProjectId(nextId);
    if (nextId) {
      setSearchParams({ projectId: nextId }, { replace: true });
    }
  }

  return (
    <div className="projects-workspace">
      <Panel>
        <PanelHeader
          title="Schedule Management"
          subtitle="Select a project to submit planned activities, durations, milestones, and review planned vs actual progress."
          actions={
            selectedProject && (
              <Link to={`/app/projects/${selectedProject.id}`}>
                <Button variant="secondary" size="sm">
                  Project Details
                </Button>
              </Link>
            )
          }
        />
        <PanelBody>
          {loading ? (
            <p className="projects-empty">Loading projects...</p>
          ) : error ? (
            <div className="projects-banner projects-banner--error" role="alert">
              <span>{error}</span>
              <Button variant="secondary" size="sm" onClick={loadProjects}>
                Retry
              </Button>
            </div>
          ) : projects.length === 0 ? (
            <div className="projects-empty">
              <p>Create a project first before adding schedule activities and milestones.</p>
              <Link to="/app/projects">
                <Button variant="primary" size="sm">
                  Go to Projects
                </Button>
              </Link>
            </div>
          ) : (
            <SelectInput
              label="Active Project"
              value={selectedProjectId}
              onChange={(event) => handleSelectProject(event.target.value)}
            >
              {projects.map((proj) => (
                <option key={proj.id} value={String(proj.id)}>
                  {proj.name} ({proj.planned_start_date} to {proj.planned_end_date})
                </option>
              ))}
            </SelectInput>
          )}
        </PanelBody>
      </Panel>

      {selectedProject && (
        <ProjectScheduleSection project={selectedProject} isOwnerManager={true} />
      )}
    </div>
  );
}
