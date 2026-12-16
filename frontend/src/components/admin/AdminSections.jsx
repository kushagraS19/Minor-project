import { useCallback, useEffect, useState } from 'react';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  fetchAdminActivityLogs,
  fetchAdminAnalyses,
  fetchAdminDelays,
  fetchAdminEvidence,
  fetchAdminProgress,
  fetchAdminProjects,
  fetchAdminSchedules,
  fetchAdminUsers,
} from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { SelectInput, TextInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import {
  AdminAnalysisDetailModal,
  AdminEvidenceModal,
  AdminProjectDetailModal,
  AdminScheduleSnapshotModal,
} from './AdminDetailModals';
import './AdminDashboard.css';

function formatLabel(value) {
  if (!value) return 'Unknown';
  return String(value)
    .split('_')
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1))
    .join(' ');
}

function formatDate(iso) {
  if (!iso) return '—';
  const dt = new Date(iso);
  return Number.isNaN(dt.getTime()) ? iso : dt.toLocaleDateString();
}

function formatDateTime(iso) {
  if (!iso) return '—';
  const dt = new Date(iso);
  return Number.isNaN(dt.getTime()) ? iso : dt.toLocaleString();
}

function toneForStatus(st) {
  if (['approved', 'completed', 'verified', 'on_track', 'active'].includes(st)) return 'on_track';
  if (['pending', 'pending_approval', 'at_risk', 'reupload_requested', 'extracted', 'processing'].includes(st)) {
    return 'at_risk';
  }
  if (['delayed', 'flagged', 'rejected', 'failed', 'outside_geofence'].includes(st)) return 'delayed';
  return 'neutral';
}

function PaginationBar({ page, pageSize, total, onPageChange }) {
  const totalPages = Math.max(1, Math.ceil((total || 0) / pageSize));
  return (
    <div className="admin-pagination">
      <span className="mono">
        Showing page {page} of {totalPages} ({total} total records)
      </span>
      <div className="admin-pagination__btns">
        <Button
          variant="secondary"
          size="sm"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
        >
          Previous
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
        >
          Next
        </Button>
      </div>
    </div>
  );
}

function useProjectFilterOptions() {
  const [options, setOptions] = useState([]);
  useEffect(() => {
    fetchAdminProjects({ page: 1, page_size: 100 })
      .then((res) => setOptions(res?.items || []))
      .catch(() => setOptions([]));
  }, []);
  return options;
}

export function AdminUsersSection() {
  const [search, setSearch] = useState('');
  const [role, setRole] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ total: 0, page_size: 15, items: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchAdminUsers({ search, role, page, page_size: 15 });
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load users.');
    } finally {
      setLoading(false);
    }
  }, [search, role, page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="admin-page">
      <Panel>
        <PanelHeader
          title="Platform Users"
          subtitle="All registered project managers, site engineers, and super administrators."
          actions={<Badge tone="blueprint">{data.total} Users</Badge>}
        />
        <PanelBody>
          <div className="admin-filters">
            <TextInput
              label="Search Name or Email"
              placeholder="Search username or email..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
            <SelectInput
              label="Role"
              value={role}
              onChange={(e) => {
                setRole(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Roles</option>
              <option value="project_manager">Project Manager</option>
              <option value="site_engineer">Site Engineer</option>
              <option value="super_admin">Super Admin</option>
            </SelectInput>
          </div>

          {error && (
            <div className="admin-banner admin-banner--error" role="alert">
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <p className="admin-cell-sub">Loading users...</p>
          ) : data.items.length === 0 ? (
            <p className="admin-cell-sub">No users match the selected filters.</p>
          ) : (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>User</th>
                      <th>Role</th>
                      <th>Created</th>
                      <th>Projects</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((u) => (
                      <tr key={u.id}>
                        <td>
                          <div className="admin-cell-stack">
                            <strong>{u.username}</strong>
                            <span className="admin-cell-sub mono">{u.email}</span>
                          </div>
                        </td>
                        <td>
                          <Badge tone={u.role === 'super_admin' ? 'blueprint' : u.role === 'project_manager' ? 'on_track' : 'neutral'}>
                            {formatLabel(u.role)}
                          </Badge>
                        </td>
                        <td className="mono">{formatDate(u.created_at)}</td>
                        <td>
                          {u.role === 'project_manager' ? (
                            <span>{u.owned_projects_count} owned project(s)</span>
                          ) : u.assigned_projects.length > 0 ? (
                            <span>{u.assigned_projects.map((p) => p.name).join(', ')}</span>
                          ) : (
                            <span className="admin-cell-sub">None</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationBar
                page={page}
                pageSize={data.page_size || 15}
                total={data.total}
                onPageChange={setPage}
              />
            </>
          )}
        </PanelBody>
      </Panel>
    </div>
  );
}

export function AdminProjectsSection() {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ total: 0, page_size: 15, items: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [inspectProjectId, setInspectProjectId] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchAdminProjects({ search, status: statusFilter, page, page_size: 15 });
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load projects.');
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="admin-page">
      <Panel>
        <PanelHeader
          title="All Platform Projects"
          subtitle="Cross-manager visibility of construction projects, teams, schedules, and authoritative progress."
          actions={<Badge tone="blueprint">{data.total} Projects</Badge>}
        />
        <PanelBody>
          <div className="admin-filters">
            <TextInput
              label="Search Project or Location"
              placeholder="Project name or city..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
            <SelectInput
              label="Status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Statuses</option>
              <option value="planned">Planned</option>
              <option value="active">Active</option>
              <option value="on_hold">On Hold</option>
              <option value="completed">Completed</option>
            </SelectInput>
          </div>

          {error && (
            <div className="admin-banner admin-banner--error" role="alert">
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <p className="admin-cell-sub">Loading platform projects...</p>
          ) : data.items.length === 0 ? (
            <p className="admin-cell-sub">No projects match the current filter.</p>
          ) : (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Project</th>
                      <th>Owner &amp; Team</th>
                      <th>Status</th>
                      <th>Progress</th>
                      <th>Timeline</th>
                      <th>Baseline</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <div className="admin-cell-stack">
                            <strong>{p.name}</strong>
                            <span className="admin-cell-sub">{p.location || 'No location'}</span>
                          </div>
                        </td>
                        <td>
                          <div className="admin-cell-stack">
                            <span>PM: {p.owner?.username}</span>
                            <span className="admin-cell-sub">
                              Eng:{' '}
                              {p.assigned_engineers?.length
                                ? p.assigned_engineers.map((e) => e.username).join(', ')
                                : 'Unassigned'}
                            </span>
                          </div>
                        </td>
                        <td>
                          <Badge tone={toneForStatus(p.status)}>{formatLabel(p.status)}</Badge>
                        </td>
                        <td className="mono">{p.overall_progress.toFixed(1)}%</td>
                        <td className="mono">
                          {p.planned_start_date} &rarr; {p.planned_end_date}
                        </td>
                        <td className="mono">
                          {p.current_schedule_version
                            ? `v${p.current_schedule_version.version_number}`
                            : '—'}
                        </td>
                        <td>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setInspectProjectId(p.id)}
                          >
                            Inspect
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationBar
                page={page}
                pageSize={data.page_size || 15}
                total={data.total}
                onPageChange={setPage}
              />
            </>
          )}
        </PanelBody>
      </Panel>

      <AdminProjectDetailModal
        projectId={inspectProjectId}
        open={Boolean(inspectProjectId)}
        onClose={() => setInspectProjectId(null)}
      />
    </div>
  );
}

export function AdminSchedulesSection() {
  const projectOptions = useProjectFilterOptions();
  const [projectId, setProjectId] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ total: 0, page_size: 15, items: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [inspectSchedule, setInspectSchedule] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchAdminSchedules({
        project_id: projectId,
        status: statusFilter,
        page,
        page_size: 15,
      });
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load schedules.');
    } finally {
      setLoading(false);
    }
  }, [projectId, statusFilter, page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="admin-page">
      <Panel>
        <PanelHeader
          title="Schedule Versions"
          subtitle="All uploaded project schedules and immutable approval versions across projects."
          actions={<Badge tone="blueprint">{data.total} Versions</Badge>}
        />
        <PanelBody>
          <div className="admin-filters">
            <SelectInput
              label="Project"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Projects</option>
              {projectOptions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectInput>
            <SelectInput
              label="Status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Statuses</option>
              <option value="approved">Approved</option>
              <option value="extracted">Pending Approval</option>
              <option value="rejected">Rejected</option>
              <option value="failed">Failed</option>
            </SelectInput>
          </div>

          {error && (
            <div className="admin-banner admin-banner--error" role="alert">
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <p className="admin-cell-sub">Loading schedule versions...</p>
          ) : data.items.length === 0 ? (
            <p className="admin-cell-sub">No uploaded schedules found.</p>
          ) : (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Project</th>
                      <th>Version</th>
                      <th>File</th>
                      <th>Uploaded By</th>
                      <th>Status</th>
                      <th>Approved</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((su) => (
                      <tr key={su.id}>
                        <td>{su.project_name}</td>
                        <td className="mono">
                          v{su.version_number}{' '}
                          {su.is_current_baseline && <Badge tone="on_track">Active</Badge>}
                        </td>
                        <td>
                          <div className="admin-cell-stack">
                            <span>{su.original_filename}</span>
                            <span className="admin-cell-sub mono">
                              {su.file_type.toUpperCase()} · {formatDate(su.created_at)}
                            </span>
                          </div>
                        </td>
                        <td>{su.uploaded_by?.username || '—'}</td>
                        <td>
                          <Badge tone={toneForStatus(su.status)}>{formatLabel(su.status)}</Badge>
                        </td>
                        <td className="mono">{formatDate(su.approved_at)}</td>
                        <td>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setInspectSchedule(su)}
                          >
                            Inspect
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationBar
                page={page}
                pageSize={data.page_size || 15}
                total={data.total}
                onPageChange={setPage}
              />
            </>
          )}
        </PanelBody>
      </Panel>

      <AdminScheduleSnapshotModal
        schedule={inspectSchedule}
        open={Boolean(inspectSchedule)}
        onClose={() => setInspectSchedule(null)}
      />
    </div>
  );
}

export function AdminEvidenceSection() {
  const projectOptions = useProjectFilterOptions();
  const [projectId, setProjectId] = useState('');
  const [mediaType, setMediaType] = useState('');
  const [locationStatus, setLocationStatus] = useState('');
  const [reviewStatus, setReviewStatus] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ total: 0, page_size: 15, items: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedEvidence, setSelectedEvidence] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchAdminEvidence({
        project_id: projectId,
        media_type: mediaType,
        location_status: locationStatus,
        review_status: reviewStatus,
        page,
        page_size: 15,
      });
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load platform evidence.');
    } finally {
      setLoading(false);
    }
  }, [projectId, mediaType, locationStatus, reviewStatus, page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="admin-page">
      <Panel>
        <PanelHeader
          title="Platform Evidence Repository"
          subtitle="All uploaded site photos and videos with GPS verification and AI processing status."
          actions={<Badge tone="blueprint">{data.total} Items</Badge>}
        />
        <PanelBody>
          <div className="admin-filters">
            <SelectInput
              label="Project"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Projects</option>
              {projectOptions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectInput>
            <SelectInput
              label="Media Type"
              value={mediaType}
              onChange={(e) => {
                setMediaType(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Media</option>
              <option value="photo">Photo</option>
              <option value="video">Video</option>
            </SelectInput>
            <SelectInput
              label="GPS Verification"
              value={locationStatus}
              onChange={(e) => {
                setLocationStatus(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All GPS States</option>
              <option value="verified">Verified</option>
              <option value="outside_geofence">Outside Geofence</option>
              <option value="unverified">Unverified</option>
            </SelectInput>
            <SelectInput
              label="Review Status"
              value={reviewStatus}
              onChange={(e) => {
                setReviewStatus(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Review States</option>
              <option value="approved">Approved</option>
              <option value="pending">Pending</option>
              <option value="flagged">Flagged</option>
              <option value="reupload_requested">Reupload Requested</option>
            </SelectInput>
          </div>

          {error && (
            <div className="admin-banner admin-banner--error" role="alert">
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <p className="admin-cell-sub">Loading evidence...</p>
          ) : data.items.length === 0 ? (
            <p className="admin-cell-sub">No evidence records match the current filters.</p>
          ) : (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Media</th>
                      <th>Project &amp; Activity</th>
                      <th>Uploaded By</th>
                      <th>GPS</th>
                      <th>AI / Review</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((ev) => (
                      <tr key={ev.id}>
                        <td>
                          <div className="admin-cell-stack">
                            <strong>{ev.original_filename}</strong>
                            <span className="admin-cell-sub mono">
                              {ev.media_type.toUpperCase()} · {(ev.file_size / 1024).toFixed(0)} KB
                            </span>
                          </div>
                        </td>
                        <td>
                          <div className="admin-cell-stack">
                            <strong>{ev.project_name}</strong>
                            <span className="admin-cell-sub">{ev.activity_name}</span>
                          </div>
                        </td>
                        <td>
                          <div className="admin-cell-stack">
                            <span>{ev.uploaded_by?.username}</span>
                            <span className="admin-cell-sub mono">{formatDate(ev.uploaded_at)}</span>
                          </div>
                        </td>
                        <td>
                          <Badge tone={toneForStatus(ev.location_verification_status)}>
                            {formatLabel(ev.location_verification_status)}
                          </Badge>
                        </td>
                        <td>
                          <div className="admin-cell-stack">
                            <Badge tone={toneForStatus(ev.review_status)}>
                              {formatLabel(ev.review_status)}
                            </Badge>
                            <span className="admin-cell-sub mono">
                              AI: {ev.ai_processing_status ? formatLabel(ev.ai_processing_status) : 'Not run'}
                            </span>
                          </div>
                        </td>
                        <td>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setSelectedEvidence(ev)}
                          >
                            Preview
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationBar
                page={page}
                pageSize={data.page_size || 15}
                total={data.total}
                onPageChange={setPage}
              />
            </>
          )}
        </PanelBody>
      </Panel>

      <AdminEvidenceModal
        evidence={selectedEvidence}
        open={Boolean(selectedEvidence)}
        onClose={() => setSelectedEvidence(null)}
      />
    </div>
  );
}

export function AdminAnalysesSection() {
  const projectOptions = useProjectFilterOptions();
  const [projectId, setProjectId] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ total: 0, page_size: 15, items: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [inspectItem, setInspectItem] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchAdminAnalyses({
        project_id: projectId,
        status: statusFilter,
        page,
        page_size: 15,
      });
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load AI analyses.');
    } finally {
      setLoading(false);
    }
  }, [projectId, statusFilter, page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="admin-page">
      <div className="admin-banner admin-banner--warn">
        <strong>Advisory Authority Notice</strong>
        <span>
          AI progress estimates generated from vision analyses are advisory only and do not become
          official project progress until approved or corrected by the owning Project Manager.
        </span>
      </div>

      <Panel>
        <PanelHeader
          title="AI Analysis Jobs & Results"
          actions={<Badge tone="blueprint">{data.total} Jobs</Badge>}
        />
        <PanelBody>
          <div className="admin-filters">
            <SelectInput
              label="Project"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Projects</option>
              {projectOptions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectInput>
            <SelectInput
              label="Job Status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Job States</option>
              <option value="completed">Completed</option>
              <option value="processing">Processing</option>
              <option value="pending">Pending</option>
              <option value="failed">Failed</option>
            </SelectInput>
          </div>

          {error && (
            <div className="admin-banner admin-banner--error" role="alert">
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <p className="admin-cell-sub">Loading AI analyses...</p>
          ) : data.items.length === 0 ? (
            <p className="admin-cell-sub">No AI analysis jobs recorded.</p>
          ) : (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Project &amp; Evidence</th>
                      <th>Job Status</th>
                      <th>AI Estimate</th>
                      <th>Confidence</th>
                      <th>Manager Review</th>
                      <th>Date</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((item) => (
                      <tr key={item.job_id}>
                        <td>
                          <div className="admin-cell-stack">
                            <strong>{item.project_name}</strong>
                            <span className="admin-cell-sub">
                              {item.activity_name} · {item.evidence_filename}
                            </span>
                          </div>
                        </td>
                        <td>
                          <Badge tone={toneForStatus(item.status)}>{formatLabel(item.status)}</Badge>
                        </td>
                        <td className="mono">
                          {item.ai_estimated_progress != null
                            ? `${item.ai_estimated_progress.toFixed(1)}%`
                            : '—'}
                        </td>
                        <td className="mono">
                          {item.overall_confidence != null
                            ? `${Math.round(item.overall_confidence * 100)}%`
                            : '—'}
                        </td>
                        <td>
                          <Badge tone={toneForStatus(item.ai_approval_status || 'neutral')}>
                            {item.ai_approval_status
                              ? formatLabel(item.ai_approval_status)
                              : 'Not aggregated'}
                          </Badge>
                        </td>
                        <td className="mono">{formatDate(item.completed_at || item.created_at)}</td>
                        <td>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setInspectItem(item)}
                          >
                            Inspect
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationBar
                page={page}
                pageSize={data.page_size || 15}
                total={data.total}
                onPageChange={setPage}
              />
            </>
          )}
        </PanelBody>
      </Panel>

      <AdminAnalysisDetailModal
        analysis={inspectItem}
        open={Boolean(inspectItem)}
        onClose={() => setInspectItem(null)}
      />
    </div>
  );
}

export function AdminProgressDelaysSection() {
  const projectOptions = useProjectFilterOptions();
  const [tab, setTab] = useState('delays'); // 'delays' | 'progress'
  const [projectId, setProjectId] = useState('');
  const [delayStatus, setDelayStatus] = useState('');
  const [approvalStatus, setApprovalStatus] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ total: 0, page_size: 15, items: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res =
        tab === 'delays'
          ? await fetchAdminDelays({ project_id: projectId, status: delayStatus, page, page_size: 15 })
          : await fetchAdminProgress({
              project_id: projectId,
              approval_status: approvalStatus,
              page,
              page_size: 15,
            });
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load progress and delay records.');
    } finally {
      setLoading(false);
    }
  }, [tab, projectId, delayStatus, approvalStatus, page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="admin-page">
      <Panel>
        <PanelHeader
          title="Progress & Delay Assessments"
          subtitle="Platform-wide progress snapshots, pending manager reviews, and deterministic schedule variance."
          actions={
            <div className="admin-tabs">
              <Button
                variant={tab === 'delays' ? 'primary' : 'secondary'}
                size="sm"
                onClick={() => {
                  setTab('delays');
                  setPage(1);
                }}
              >
                Delay Assessments
              </Button>
              <Button
                variant={tab === 'progress' ? 'primary' : 'secondary'}
                size="sm"
                onClick={() => {
                  setTab('progress');
                  setPage(1);
                }}
              >
                Progress Records
              </Button>
            </div>
          }
        />
        <PanelBody>
          <div className="admin-filters">
            <SelectInput
              label="Project"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Projects</option>
              {projectOptions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectInput>

            {tab === 'delays' ? (
              <SelectInput
                label="Delay Status"
                value={delayStatus}
                onChange={(e) => {
                  setDelayStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All Delay States</option>
                <option value="delayed">Delayed</option>
                <option value="at_risk">At Risk</option>
                <option value="on_track">On Track</option>
                <option value="not_yet_due">Not Yet Due</option>
              </SelectInput>
            ) : (
              <SelectInput
                label="Approval Status"
                value={approvalStatus}
                onChange={(e) => {
                  setApprovalStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All Approval States</option>
                <option value="approved">Approved</option>
                <option value="corrected">Corrected</option>
                <option value="pending_approval">Pending Approval</option>
                <option value="rejected">Rejected</option>
              </SelectInput>
            )}
          </div>

          {error && (
            <div className="admin-banner admin-banner--error" role="alert">
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <p className="admin-cell-sub">Loading records...</p>
          ) : data.items.length === 0 ? (
            <p className="admin-cell-sub">No records match the current filter.</p>
          ) : tab === 'delays' ? (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Project &amp; Activity</th>
                      <th>Status</th>
                      <th>Variance</th>
                      <th>Baseline</th>
                      <th>Explanation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((d) => (
                      <tr key={d.id}>
                        <td>
                          <div className="admin-cell-stack">
                            <strong>{d.project_name}</strong>
                            <span className="admin-cell-sub">{d.activity_name}</span>
                          </div>
                        </td>
                        <td>
                          <Badge tone={toneForStatus(d.status)}>{formatLabel(d.status)}</Badge>
                        </td>
                        <td className="mono">{d.variance_days}d</td>
                        <td className="mono">
                          {d.schedule_version_id ? `#${d.schedule_version_id}` : '—'}
                        </td>
                        <td>{d.explanation || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationBar
                page={page}
                pageSize={data.page_size || 15}
                total={data.total}
                onPageChange={setPage}
              />
            </>
          ) : (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Project &amp; Activity</th>
                      <th>Source</th>
                      <th>Approval</th>
                      <th>Progress</th>
                      <th>Recorded</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((pr) => (
                      <tr key={pr.id}>
                        <td>
                          <div className="admin-cell-stack">
                            <strong>{pr.project_name}</strong>
                            <span className="admin-cell-sub">{pr.activity_name}</span>
                          </div>
                        </td>
                        <td>
                          <Badge tone={pr.source === 'manual_confirmation' ? 'on_track' : 'blueprint'}>
                            {formatLabel(pr.source)}
                          </Badge>
                        </td>
                        <td>
                          <Badge tone={toneForStatus(pr.approval_status)}>
                            {formatLabel(pr.approval_status)}
                          </Badge>
                        </td>
                        <td className="mono">{pr.progress_percentage.toFixed(1)}%</td>
                        <td className="mono">{formatDateTime(pr.recorded_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationBar
                page={page}
                pageSize={data.page_size || 15}
                total={data.total}
                onPageChange={setPage}
              />
            </>
          )}
        </PanelBody>
      </Panel>
    </div>
  );
}

export function AdminActivityLogsSection() {
  const projectOptions = useProjectFilterOptions();
  const [projectId, setProjectId] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ total: 0, page_size: 15, items: [], note: '' });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchAdminActivityLogs({ project_id: projectId, page, page_size: 15 });
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load activity logs.');
    } finally {
      setLoading(false);
    }
  }, [projectId, page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="admin-page">
      <div className="admin-banner">
        <strong>Audit Scope Note</strong>
        <span>
          {data.note ||
            'Displays existing immutable evidence review & reassignment audit records from evidence_review_events. No separate system-wide auth/CRUD audit table exists in the current schema.'}
        </span>
      </div>

      <Panel>
        <PanelHeader
          title="Evidence Review Audit Log"
          actions={<Badge tone="blueprint">{data.total} Events</Badge>}
        />
        <PanelBody>
          <div className="admin-filters">
            <SelectInput
              label="Project"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Projects</option>
              {projectOptions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectInput>
          </div>

          {error && (
            <div className="admin-banner admin-banner--error" role="alert">
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <p className="admin-cell-sub">Loading audit events...</p>
          ) : data.items.length === 0 ? (
            <p className="admin-cell-sub">No audit log records found.</p>
          ) : (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Project</th>
                      <th>Action</th>
                      <th>Transition</th>
                      <th>Actor</th>
                      <th>Notes</th>
                      <th>Timestamp</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((ev) => (
                      <tr key={ev.id}>
                        <td>{ev.project_name}</td>
                        <td className="mono">{formatLabel(ev.action_type)}</td>
                        <td className="mono">
                          {ev.previous_review_status || '—'} &rarr; {ev.new_review_status || '—'}
                        </td>
                        <td>{ev.acted_by?.username || '—'}</td>
                        <td>{ev.notes || '—'}</td>
                        <td className="mono">{formatDateTime(ev.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationBar
                page={page}
                pageSize={data.page_size || 15}
                total={data.total}
                onPageChange={setPage}
              />
            </>
          )}
        </PanelBody>
      </Panel>
    </div>
  );
}

export function AdminSettingsSection() {
  const { user } = useAuthSession();

  return (
    <div className="admin-page">
      <Panel>
        <PanelHeader
          title="Super Admin Account & Platform Access"
          subtitle="Authenticated administrator identity and strict backend role isolation rules."
          actions={<Badge tone="blueprint">Super Admin</Badge>}
        />
        <PanelBody>
          <div className="admin-kv-grid">
            <div className="admin-kv">
              <span className="admin-kv__label">Username</span>
              <strong>{user?.username || '—'}</strong>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Email</span>
              <span className="mono">{user?.email || '—'}</span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Role</span>
              <span className="mono">{user?.role || '—'}</span>
            </div>
            <div className="admin-kv">
              <span className="admin-kv__label">Account Created</span>
              <span className="mono">{formatDateTime(user?.created_at)}</span>
            </div>
          </div>

          <div className="admin-banner" style={{ marginTop: 12 }}>
            <strong>Role Isolation Policy</strong>
            <span>
              Super Admin accounts hold read-only cross-platform visibility through{' '}
              <code>/api/admin/*</code> and cannot self-register via public endpoints or act as an
              ordinary Project Manager or Site Engineer in workspace mutation routes.
            </span>
          </div>
        </PanelBody>
      </Panel>
    </div>
  );
}
