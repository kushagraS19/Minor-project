import { useCallback, useEffect, useState } from 'react';
import { fetchAdminOverview } from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import './AdminDashboard.css';

function formatLabel(value) {
  if (!value) return 'Unknown';
  return String(value)
    .split('_')
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1))
    .join(' ');
}

function BarSeriesChart({ items, fillClass = '' }) {
  if (!items || items.length === 0) {
    return <p className="admin-cell-sub">No records available yet.</p>;
  }
  const maxVal = Math.max(...items.map((i) => Number(i.value || 0)), 1);
  return (
    <div className="admin-chart-list">
      {items.map((item) => {
        const val = Number(item.value || 0);
        const pct = Math.max(2, Math.round((val / maxVal) * 100));
        return (
          <div key={item.label} className="admin-bar-row">
            <div className="admin-bar-row__meta">
              <span>{formatLabel(item.label)}</span>
              <strong className="mono">{val}</strong>
            </div>
            <div className="admin-bar-track" aria-hidden="true">
              <div
                className={`admin-bar-fill ${fillClass}`}
                style={{ width: `${val === 0 ? 0 : pct}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function EvidenceTimelineChart({ items }) {
  if (!items || items.length === 0) {
    return <p className="admin-cell-sub">No evidence upload timeline points yet.</p>;
  }
  const width = 340;
  const height = 110;
  const padX = 16;
  const padY = 14;
  const plotW = width - padX * 2;
  const plotH = height - padY * 2;
  const maxY = Math.max(...items.map((i) => Number(i.value || 0)), 1);

  const coords = items.map((item, idx) => {
    const x =
      items.length === 1
        ? width / 2
        : padX + (idx / Math.max(items.length - 1, 1)) * plotW;
    const y = height - padY - (Number(item.value || 0) / maxY) * plotH;
    return { x, y, label: item.label, value: Number(item.value || 0) };
  });

  const polyline = coords.map((pt) => `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`).join(' ');

  return (
    <div className="admin-chart-list">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', maxHeight: 130, display: 'block' }}
        role="img"
        aria-label="Evidence uploads over time"
      >
        <line
          x1={padX}
          y1={height - padY}
          x2={width - padX}
          y2={height - padY}
          stroke="var(--border-hairline)"
          strokeWidth="1"
        />
        {coords.length > 1 && (
          <polyline
            fill="none"
            stroke="var(--accent-blueprint)"
            strokeWidth="2"
            points={polyline}
          />
        )}
        {coords.map((pt) => (
          <circle
            key={pt.label}
            cx={pt.x}
            cy={pt.y}
            r="4"
            fill="var(--accent-brand)"
          >
            <title>{`${pt.label}: ${pt.value} upload(s)`}</title>
          </circle>
        ))}
      </svg>
      <div className="admin-bar-row__meta mono">
        <span>{items[0]?.label}</span>
        <span>{items[items.length - 1]?.label}</span>
      </div>
    </div>
  );
}

export function AdminOverviewSection() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchAdminOverview();
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load platform overview.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) {
    return (
      <Panel>
        <PanelBody>
          <p className="admin-cell-sub">Loading platform-wide overview...</p>
        </PanelBody>
      </Panel>
    );
  }

  if (error || !data) {
    return (
      <div className="admin-banner admin-banner--error" role="alert">
        <strong>Overview failed</strong>
        <span>{error || 'No overview payload returned.'}</span>
        <div>
          <Button variant="secondary" size="sm" onClick={load}>
            Retry
          </Button>
        </div>
      </div>
    );
  }

  const kpis = [
    { label: 'Total Users', value: data.total_users },
    { label: 'Project Managers', value: data.total_project_managers },
    { label: 'Site Engineers', value: data.total_site_engineers },
    { label: 'Total Projects', value: data.total_projects },
    { label: 'Active Projects', value: data.active_projects },
    { label: 'Total Activities', value: data.total_activities },
    { label: 'Uploaded Evidence', value: data.total_evidences },
    { label: 'AI Analyses', value: data.total_analyses },
    { label: 'Pending Reviews', value: data.pending_manager_reviews },
    { label: 'Delayed Activities', value: data.delayed_activities },
  ];

  return (
    <div className="admin-page">
      <div className="admin-kpi-grid">
        {kpis.map((item) => (
          <div key={item.label} className="admin-kpi-card">
            <span className="admin-kpi-card__label">{item.label}</span>
            <strong className="admin-kpi-card__value mono">{item.value}</strong>
          </div>
        ))}
      </div>

      <div className="admin-charts-grid">
        <Panel>
          <PanelHeader
            title="Users by Role"
            actions={<Badge tone="blueprint">{data.total_users} Total</Badge>}
          />
          <PanelBody>
            <BarSeriesChart items={data.users_by_role} />
          </PanelBody>
        </Panel>

        <Panel>
          <PanelHeader
            title="Projects by Status"
            actions={<Badge tone="on_track">{data.active_projects} Active</Badge>}
          />
          <PanelBody>
            <BarSeriesChart items={data.projects_by_status} fillClass="admin-bar-fill--ok" />
          </PanelBody>
        </Panel>

        <Panel>
          <PanelHeader title="Evidence Uploads Over Time" />
          <PanelBody>
            <EvidenceTimelineChart items={data.evidence_uploads_over_time} />
          </PanelBody>
        </Panel>

        <Panel>
          <PanelHeader title="AI Analysis Status Distribution" />
          <PanelBody>
            <BarSeriesChart items={data.analyses_by_status} fillClass="admin-bar-fill--accent" />
          </PanelBody>
        </Panel>
      </div>

      <Panel>
        <PanelHeader
          title="Project Progress Overview"
          subtitle="Authoritative progress across platform projects (manager-confirmed takes precedence over AI estimates)."
        />
        <PanelBody>
          {data.project_progress_overview?.length === 0 ? (
            <p className="admin-cell-sub">No projects registered yet.</p>
          ) : (
            <div className="admin-chart-list">
              {data.project_progress_overview.map((proj) => (
                <div key={proj.project_id} className="admin-bar-row">
                  <div className="admin-bar-row__meta">
                    <span>
                      <strong>{proj.name}</strong>{' '}
                      <span className="admin-cell-sub mono">
                        ({proj.activity_count} activities · {formatLabel(proj.status)})
                      </span>
                    </span>
                    <strong className="mono">{Number(proj.overall_progress).toFixed(1)}%</strong>
                  </div>
                  <div className="admin-bar-track" aria-hidden="true">
                    <div
                      className="admin-bar-fill admin-bar-fill--ok"
                      style={{ width: `${Math.max(0, Math.min(100, proj.overall_progress))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </PanelBody>
      </Panel>
    </div>
  );
}
