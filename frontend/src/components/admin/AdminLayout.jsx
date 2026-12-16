import { useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { ADMIN_NAV_ITEMS } from '../../config/adminNavigation';
import { Topbar } from '../layout/Topbar';
import { BrandMark, CloseIcon, MenuIcon, SidebarToggleIcon } from '../ui/Icons';
import '../layout/AppLayout.css';
import '../layout/Sidebar.css';
import '../layout/MobileNav.css';

export function AdminLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const location = useLocation();

  useEffect(() => {
    if (!drawerOpen) return undefined;
    function onKeyDown(e) {
      if (e.key === 'Escape') setDrawerOpen(false);
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [drawerOpen]);

  const currentRoute =
    ADMIN_NAV_ITEMS.find((item) =>
      item.end ? location.pathname === item.path : location.pathname.startsWith(item.path)
    ) || ADMIN_NAV_ITEMS[0];

  const breadcrumbs =
    currentRoute.path === '/admin'
      ? [{ label: 'SiteSightAI', to: '/' }, { label: 'Super Admin' }, { label: 'Overview' }]
      : [
          { label: 'SiteSightAI', to: '/' },
          { label: 'Super Admin', to: '/admin' },
          { label: currentRoute.label },
        ];

  const mobileQuickPaths = new Set(['/admin', '/admin/users', '/admin/projects', '/admin/evidence']);
  const quickItems = ADMIN_NAV_ITEMS.filter((item) => mobileQuickPaths.has(item.path));

  return (
    <div className="app-layout">
      <aside
        className={`app-sidebar ${collapsed ? 'app-sidebar--collapsed' : ''}`}
        aria-label="Super Admin sidebar"
      >
        <div className="app-sidebar__top">
          <Link to="/admin" className="app-sidebar__brand" title="SiteSightAI Admin Console">
            <BrandMark size={22} />
            {!collapsed && (
              <div className="app-sidebar__wordmark">
                <span className="app-sidebar__title">SiteSightAI</span>
                <span className="app-sidebar__sub mono">Super Admin</span>
              </div>
            )}
          </Link>

          <button
            type="button"
            className="app-sidebar__collapse-btn"
            onClick={() => setCollapsed((prev) => !prev)}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
          >
            <SidebarToggleIcon collapsed={collapsed} />
          </button>
        </div>

        <nav className="app-sidebar__nav" aria-label="Admin sections">
          {ADMIN_NAV_ITEMS.map((item) => {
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
          <Link to="/" className="app-sidebar__landing-link">
            <span className="mono">{collapsed ? '←' : '← Public Site'}</span>
          </Link>
        </div>
      </aside>

      <div className="app-layout__main-column">
        <Topbar
          pageTitle={currentRoute.label}
          breadcrumbs={breadcrumbs}
          onOpenMobileNav={() => setDrawerOpen(true)}
        />

        <main className="app-layout__content">
          <div className="app-layout__inner">
            <Outlet />
          </div>
        </main>
      </div>

      {drawerOpen && (
        <div className="mobile-drawer-backdrop" role="presentation" onClick={() => setDrawerOpen(false)}>
          <aside
            className="mobile-drawer"
            aria-label="Admin mobile menu"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mobile-drawer__head">
              <div className="mobile-drawer__brand">
                <BrandMark size={20} />
                <div>
                  <div className="mobile-drawer__name">SiteSightAI</div>
                  <div className="mobile-drawer__sub mono">Super Admin Console</div>
                </div>
              </div>
              <button
                type="button"
                className="mobile-drawer__close"
                aria-label="Close admin menu"
                onClick={() => setDrawerOpen(false)}
              >
                <CloseIcon size={16} />
              </button>
            </div>
            <nav className="mobile-drawer__nav" aria-label="All admin modules">
              {ADMIN_NAV_ITEMS.map((item) => {
                const IconComponent = item.icon;
                return (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    end={item.end}
                    onClick={() => setDrawerOpen(false)}
                    className={({ isActive }) =>
                      `mobile-drawer__link ${isActive ? 'mobile-drawer__link--active' : ''}`
                    }
                  >
                    <IconComponent size={16} />
                    <span>{item.label}</span>
                  </NavLink>
                );
              })}
            </nav>
            <div className="mobile-drawer__footer">
              <Link to="/" className="mobile-drawer__landing" onClick={() => setDrawerOpen(false)}>
                <span className="mono">← Back to Landing Overview</span>
              </Link>
            </div>
          </aside>
        </div>
      )}

      <nav className="mobile-bottom-bar" aria-label="Quick admin navigation">
        {quickItems.map((item) => {
          const IconComponent = item.icon;
          return (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.end}
              className={({ isActive }) =>
                `mobile-bottom-bar__item ${isActive ? 'mobile-bottom-bar__item--active' : ''}`
              }
            >
              <IconComponent size={16} />
              <span>{item.shortLabel}</span>
            </NavLink>
          );
        })}
        <button
          type="button"
          className="mobile-bottom-bar__item"
          onClick={() => setDrawerOpen(true)}
          aria-label="More admin modules"
        >
          <MenuIcon size={16} />
          <span>More</span>
        </button>
      </nav>
    </div>
  );
}
