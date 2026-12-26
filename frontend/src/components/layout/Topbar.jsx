import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  fetchNotifications,
  fetchUnreadNotificationCount,
  markAllNotificationsRead,
  markNotificationRead,
} from '../../services/apiClient';
import {
  applyNotificationReadState,
  formatNotificationTime,
  resolveNotificationLink,
} from '../../utils/notificationUtils';
import { Badge } from '../ui/Badge';
import { BellIcon, BrandMark, MenuIcon, UserIcon } from '../ui/Icons';
import './Topbar.css';

export function Topbar({ pageTitle, breadcrumbs = [], onOpenMobileNav }) {
  const navigate = useNavigate();
  const { user, isAuthenticated, signOut } = useAuthSession();
  const [openMenu, setOpenMenu] = useState(null); // 'notifications' | 'profile' | null
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loadingNotifications, setLoadingNotifications] = useState(false);
  const [notificationsError, setNotificationsError] = useState('');
  const [markingAll, setMarkingAll] = useState(false);
  const actionsRef = useRef(null);

  const loadUnreadCount = useCallback(async () => {
    if (!isAuthenticated) {
      setUnreadCount(0);
      return;
    }
    try {
      const data = await fetchUnreadNotificationCount();
      setUnreadCount(Number(data?.unread_count) || 0);
    } catch {
      // Keep existing badge count on transient poll errors
    }
  }, [isAuthenticated]);

  const loadNotifications = useCallback(async () => {
    if (!isAuthenticated) {
      setNotifications([]);
      setUnreadCount(0);
      return;
    }
    setLoadingNotifications(true);
    setNotificationsError('');
    try {
      const data = await fetchNotifications({ limit: 20 });
      setNotifications(Array.isArray(data?.items) ? data.items : []);
      setUnreadCount(Number(data?.unread_count) || 0);
    } catch (err) {
      setNotificationsError(err?.message || 'Unable to load notifications.');
    } finally {
      setLoadingNotifications(false);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    if (!isAuthenticated) {
      setNotifications([]);
      setUnreadCount(0);
      setNotificationsError('');
      return undefined;
    }
    loadUnreadCount();
    const timer = window.setInterval(loadUnreadCount, 60000);
    return () => window.clearInterval(timer);
  }, [isAuthenticated, user?.id, loadUnreadCount]);

  useEffect(() => {
    if (openMenu === 'notifications' && isAuthenticated) {
      loadNotifications();
    }
  }, [openMenu, isAuthenticated, loadNotifications]);

  async function handleNotificationClick(item) {
    if (!item.is_read) {
      setNotifications((prev) => applyNotificationReadState(prev, item.id));
      setUnreadCount((prev) => Math.max(0, prev - 1));
      try {
        await markNotificationRead(item.id);
      } catch {
        loadNotifications();
      }
    }
    setOpenMenu(null);
    const target = resolveNotificationLink(item.link_path);
    if (target) {
      navigate(target);
    }
  }

  async function handleMarkAllRead() {
    if (markingAll || unreadCount === 0) return;
    setMarkingAll(true);
    try {
      await markAllNotificationsRead();
      setNotifications((prev) => prev.map((item) => ({ ...item, is_read: true })));
      setUnreadCount(0);
    } catch (err) {
      setNotificationsError(err?.message || 'Could not mark notifications as read.');
    } finally {
      setMarkingAll(false);
    }
  }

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
            className={`app-topbar__icon-btn app-topbar__bell-btn ${
              openMenu === 'notifications' ? 'app-topbar__icon-btn--active' : ''
            }`}
            aria-label={
              unreadCount > 0 ? `Notifications (${unreadCount} unread)` : 'Notifications'
            }
            aria-expanded={openMenu === 'notifications'}
            onClick={() =>
              setOpenMenu((prev) => (prev === 'notifications' ? null : 'notifications'))
            }
          >
            <BellIcon size={16} />
            {isAuthenticated && unreadCount > 0 && (
              <span className="app-topbar__notif-count mono" aria-hidden="true">
                {unreadCount > 99 ? '99+' : unreadCount}
              </span>
            )}
          </button>

          {openMenu === 'notifications' && (
            <div
              className="panel app-topbar__dropdown app-topbar__dropdown--notifications"
              role="region"
              aria-label="Notifications"
            >
              <div className="app-topbar__dropdown-head">
                <span className="mono">
                  Notifications{unreadCount > 0 ? ` (${unreadCount})` : ''}
                </span>
                {isAuthenticated && unreadCount > 0 ? (
                  <button
                    type="button"
                    className="app-topbar__mark-all-btn"
                    disabled={markingAll}
                    onClick={handleMarkAllRead}
                  >
                    {markingAll ? 'Updating...' : 'Mark all read'}
                  </button>
                ) : (
                  <Badge tone="neutral">{isAuthenticated ? 'Caught up' : 'Signed Out'}</Badge>
                )}
              </div>
              <div className="app-topbar__dropdown-body app-topbar__notif-body">
                {!isAuthenticated ? (
                  <p className="app-topbar__dropdown-empty">
                    Sign in to view project and evidence notifications.
                  </p>
                ) : loadingNotifications && notifications.length === 0 ? (
                  <p className="app-topbar__dropdown-empty">Loading notifications...</p>
                ) : notificationsError ? (
                  <div className="app-topbar__notif-error">
                    <p className="app-topbar__dropdown-empty">{notificationsError}</p>
                    <button
                      type="button"
                      className="app-topbar__dropdown-link"
                      onClick={loadNotifications}
                    >
                      Retry
                    </button>
                  </div>
                ) : notifications.length === 0 ? (
                  <p className="app-topbar__dropdown-empty">
                    No notifications yet. Updates for assignments, evidence reviews, schedules, and
                    progress will appear here.
                  </p>
                ) : (
                  <ul className="app-topbar__notif-list">
                    {notifications.map((item) => (
                      <li key={item.id}>
                        <button
                          type="button"
                          className={`app-topbar__notif-item ${
                            item.is_read ? '' : 'app-topbar__notif-item--unread'
                          }`}
                          onClick={() => handleNotificationClick(item)}
                        >
                          <div className="app-topbar__notif-row">
                            <span className="app-topbar__notif-title">{item.title}</span>
                            <span className="app-topbar__notif-time mono">
                              {formatNotificationTime(item.created_at)}
                            </span>
                          </div>
                          <span className="app-topbar__notif-msg">{item.message}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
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
