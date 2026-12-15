import { Link, NavLink } from 'react-router-dom';
import { getNavItemsForRole } from '../../config/appNavigation';
import { useAuthSession } from '../../hooks/useAuthSession';
import { BrandMark, SidebarToggleIcon } from '../ui/Icons';
import './Sidebar.css';

export function Sidebar({ collapsed, onToggleCollapse }) {
  const { user } = useAuthSession();
  const navItems = getNavItemsForRole(user?.role);
  const homePath = user?.role === 'site_engineer' ? '/app/projects' : '/app';

  return (
    <aside
      className={`app-sidebar ${collapsed ? 'app-sidebar--collapsed' : ''}`}
      aria-label="Application sidebar"
    >
      <div className="app-sidebar__top">
        <Link to={homePath} className="app-sidebar__brand" title="SiteSightAI Workspace">
          <BrandMark size={22} />
          {!collapsed && (
            <div className="app-sidebar__wordmark">
              <span className="app-sidebar__title">SiteSightAI</span>
              <span className="app-sidebar__sub mono">Workspace</span>
            </div>
          )}
        </Link>

        <button
          type="button"
          className="app-sidebar__collapse-btn"
          onClick={onToggleCollapse}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-expanded={!collapsed}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          <SidebarToggleIcon collapsed={collapsed} />
        </button>
      </div>

      <nav className="app-sidebar__nav" aria-label="Workspace modules">
        {navItems.map((item) => {
          const IconComponent = item.icon;
          return (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.end}
              title={collapsed ? item.label : undefined}
              className={({ isActive }) =>
                `app-sidebar__link ${isActive ? 'app-sidebar__link--active' : ''}`
              }
            >
              <span className="app-sidebar__icon">
                <IconComponent size={16} />
              </span>
              {!collapsed && <span className="app-sidebar__label">{item.label}</span>}
            </NavLink>
          );
        })}
      </nav>

      <div className="app-sidebar__footer">
        <Link
          to="/"
          className="app-sidebar__landing-link"
          title={collapsed ? 'Public Landing Page' : undefined}
        >
          <span className="mono">{collapsed ? '←' : '← Public Site'}</span>
        </Link>
      </div>
    </aside>
  );
}
