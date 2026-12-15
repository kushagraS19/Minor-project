import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Badge } from '../ui/Badge';
import { BellIcon, BrandMark, MenuIcon, UserIcon } from '../ui/Icons';
import './Topbar.css';

export function Topbar({ pageTitle, breadcrumbs = [], onOpenMobileNav }) {
  const [openMenu, setOpenMenu] = useState(null); // 'notifications' | 'profile' | null
  const actionsRef = useRef(null);

  useEffect(() => {
    function handleOutsideClick(event) {
      if (actionsRef.current && !actionsRef.current.contains(event.target)) {
        setOpenMenu(null);
      }
    }
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        setOpenMenu(null);
      }
    }
    document.addEventListener('mousedown', handleOutsideClick);
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleOutsideClick);
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, []);

  return (
    <header className="app-topbar">
      <div className="app-topbar__left">
        <button
          type="button"
          className="app-topbar__menu-btn"
          aria-label="Open navigation menu"
          onClick={onOpenMobileNav}
        >
          <MenuIcon size={18} />
        </button>

        <Link to="/app" className="app-topbar__mobile-brand" aria-label="SiteSightAI Workspace">
          <BrandMark size={20} />
        </Link>

        <div className="app-topbar__titles">
          <nav className="app-topbar__breadcrumbs mono" aria-label="Breadcrumb">
            {breadcrumbs.map((crumb, index) => (
              <span key={crumb.label} className="app-topbar__crumb">
                {index > 0 && <span className="app-topbar__sep">/</span>}
                {crumb.to ? <Link to={crumb.to}>{crumb.label}</Link> : <span>{crumb.label}</span>}
              </span>
            ))}
          </nav>
          <h1 className="app-topbar__title">{pageTitle}</h1>
        </div>
      </div>

      <div className="app-topbar__actions" ref={actionsRef}>
        <div className="app-topbar__menu-wrap">
          <button
            type="button"
            className={`app-topbar__icon-btn ${
              openMenu === 'notifications' ? 'app-topbar__icon-btn--active' : ''
            }`}
            aria-label="Notifications"
            aria-expanded={openMenu === 'notifications'}
            onClick={() =>
              setOpenMenu((prev) => (prev === 'notifications' ? null : 'notifications'))
            }
          >
            <BellIcon size={16} />
          </button>

          {openMenu === 'notifications' && (
            <div className="panel app-topbar__dropdown" role="region" aria-label="Notifications">
              <div className="app-topbar__dropdown-head">
                <span className="mono">Notifications</span>
                <Badge tone="neutral">Placeholder</Badge>
              </div>
              <div className="app-topbar__dropdown-body">
                <p className="app-topbar__dropdown-empty">
                  No unread notifications. Backend event alerts will appear here once API
                  integration is connected.
                </p>
              </div>
            </div>
          )}
        </div>

        <div className="app-topbar__menu-wrap">
          <button
            type="button"
            className={`app-topbar__profile-btn ${
              openMenu === 'profile' ? 'app-topbar__icon-btn--active' : ''
            }`}
            aria-label="User profile menu"
            aria-expanded={openMenu === 'profile'}
            onClick={() => setOpenMenu((prev) => (prev === 'profile' ? null : 'profile'))}
          >
            <UserIcon size={15} />
            <span className="app-topbar__profile-label">Session</span>
          </button>

          {openMenu === 'profile' && (
            <div className="panel app-topbar__dropdown" role="menu" aria-label="Profile options">
              <div className="app-topbar__dropdown-head">
                <span className="mono">Account Session</span>
                <Badge tone="blueprint">Guest</Badge>
              </div>
              <div className="app-topbar__dropdown-body">
                <p className="app-topbar__dropdown-empty">
                  Authentication is not connected yet. Project Manager and Site Engineer
                  profiles will appear here after auth integration.
                </p>
                <div className="app-topbar__dropdown-links">
                  <Link
                    to="/"
                    className="app-topbar__dropdown-link"
                    onClick={() => setOpenMenu(null)}
                  >
                    Return to Landing Page
                  </Link>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
