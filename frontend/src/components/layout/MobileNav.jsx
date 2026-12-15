import { useEffect } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { getNavItemsForRole, MOBILE_PRIMARY_PATHS } from '../../config/appNavigation';
import { useAuthSession } from '../../hooks/useAuthSession';
import { BrandMark, CloseIcon, MenuIcon } from '../ui/Icons';
import './MobileNav.css';

export function MobileNav({ drawerOpen, onOpenDrawer, onCloseDrawer }) {
  const { user } = useAuthSession();
  const navItems = getNavItemsForRole(user?.role);

  useEffect(() => {
    if (!drawerOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        onCloseDrawer();
      }
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [drawerOpen, onCloseDrawer]);

  const quickItems = navItems.filter((item) => MOBILE_PRIMARY_PATHS.has(item.path));

  return (
    <>
      {drawerOpen && (
        <div
          className="mobile-drawer-backdrop"
          role="presentation"
          onClick={onCloseDrawer}
        >
          <aside
            className="mobile-drawer"
            aria-label="Mobile navigation menu"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="mobile-drawer__head">
              <div className="mobile-drawer__brand">
                <BrandMark size={20} />
                <div>
                  <div className="mobile-drawer__name">SiteSightAI</div>
                  <div className="mobile-drawer__sub mono">Application Menu</div>
                </div>
              </div>
              <button
                type="button"
                className="mobile-drawer__close"
                aria-label="Close navigation menu"
                onClick={onCloseDrawer}
              >
                <CloseIcon size={16} />
              </button>
            </div>

            <nav className="mobile-drawer__nav" aria-label="All workspace sections">
              {navItems.map((item) => {
                const IconComponent = item.icon;
                return (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    end={item.end}
                    onClick={onCloseDrawer}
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
              <Link to="/" className="mobile-drawer__landing" onClick={onCloseDrawer}>
                <span className="mono">← Back to Landing Overview</span>
              </Link>
            </div>
          </aside>
        </div>
      )}

      <nav className="mobile-bottom-bar" aria-label="Quick mobile navigation">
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
          onClick={onOpenDrawer}
          aria-label="More workspace modules"
        >
          <MenuIcon size={16} />
          <span>More</span>
        </button>
      </nav>
    </>
  );
}
