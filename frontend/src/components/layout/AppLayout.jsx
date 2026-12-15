import { useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { APP_NAV_ITEMS } from '../../config/appNavigation';
import { MobileNav } from './MobileNav';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import './AppLayout.css';

export function AppLayout() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const location = useLocation();

  const currentRoute =
    APP_NAV_ITEMS.find((item) =>
      item.end ? location.pathname === item.path : location.pathname.startsWith(item.path)
    ) || APP_NAV_ITEMS[0];

  const breadcrumbs =
    currentRoute.path === '/app'
      ? [{ label: 'SiteSightAI', to: '/' }, { label: 'Overview' }]
      : [
          { label: 'SiteSightAI', to: '/' },
          { label: 'Workspace', to: '/app' },
          { label: currentRoute.label },
        ];

  return (
    <div className="app-layout">
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
      />

      <div className="app-layout__main-column">
        <Topbar
          pageTitle={currentRoute.label}
          breadcrumbs={breadcrumbs}
          onOpenMobileNav={() => setMobileDrawerOpen(true)}
        />

        <main className="app-layout__content">
          <div className="app-layout__inner">
            <Outlet />
          </div>
        </main>
      </div>

      <MobileNav
        drawerOpen={mobileDrawerOpen}
        onOpenDrawer={() => setMobileDrawerOpen(true)}
        onCloseDrawer={() => setMobileDrawerOpen(false)}
      />
    </div>
  );
}
