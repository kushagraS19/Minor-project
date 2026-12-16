import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import { Badge } from '../ui/Badge';
import { BellIcon, BrandMark, MenuIcon, UserIcon } from '../ui/Icons';
import './Topbar.css';

export function Topbar({ pageTitle, breadcrumbs = [], onOpenMobileNav }) {
  const navigate = useNavigate();
  const { user, isAuthenticated, signOut } = useAuthSession();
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

        <Link
          to={
            user?.role === 'super_admin'
              ? '/admin'
              : user?.role === 'site_engineer'
                ? '/app/projects'
                : '/app'
          }
          className="app-topbar__mobile-brand"
          aria-label="SiteSightAI Workspace"
        >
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
            <span className="app-topbar__profile-label">
              {isAuthenticated ? user.username : 'Sign in'}
            </span>
          </button>

          {openMenu === 'profile' && (
            <div className="panel app-topbar__dropdown" role="menu" aria-label="Profile options">
              <div className="app-topbar__dropdown-head">
                <span className="mono">{isAuthenticated ? user.username : 'Account Session'}</span>
                <Badge tone={isAuthenticated ? 'on_track' : 'blueprint'}>
                  {isAuthenticated
                    ? user.role === 'super_admin'
                      ? 'Super Admin'
                      : user.role === 'site_engineer'
                        ? 'Site Engineer'
                        : 'Project Manager'
                    : 'Signed Out'}
                </Badge>
              </div>
              <div className="app-topbar__dropdown-body">
                {isAuthenticated ? (
                  <>
                    <p className="app-topbar__dropdown-empty">
                      Signed in as <span className="mono">{user.email}</span>.
                    </p>
                    <div className="app-topbar__dropdown-links">
                      <button
                        type="button"
                        className="app-topbar__dropdown-link"
                        onClick={() => {
                          signOut();
                          setOpenMenu(null);
                          navigate('/login');
                        }}
                      >
                        Sign out
                      </button>
                      <Link
                        to="/"
                        className="app-topbar__dropdown-link"
                        onClick={() => setOpenMenu(null)}
                      >
                        Return to Landing Page
                      </Link>
                    </div>
                  </>
                ) : (
                  <>
                    <p className="app-topbar__dropdown-empty">
                      Sign in with a Project Manager or Site Engineer account to configure site
                      geofences and submit verified evidence.
                    </p>
                    <div className="app-topbar__dropdown-links">
                      <Link
                        to="/login"
                        className="app-topbar__dropdown-link"
                        onClick={() => setOpenMenu(null)}
                      >
                        Sign in to Workspace
                      </Link>
                      <Link
                        to="/register"
                        className="app-topbar__dropdown-link"
                        onClick={() => setOpenMenu(null)}
                      >
                        Create Account
                      </Link>
                    </div>
                  </>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
