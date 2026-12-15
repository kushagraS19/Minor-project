import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuthSession } from '../hooks/useAuthSession';
import { getDefaultRouteForRole } from '../services/apiClient';
import { BrandMark, MenuIcon } from './ui/Icons';
import './Navbar.css';

export function Navbar() {
  const [menuOpen, setMenuOpen] = useState(false);
  const { user, isAuthenticated, signOut } = useAuthSession();
  const workspaceRoute = getDefaultRouteForRole(user?.role);

  return (
    <header className="navbar">
      <div className="container navbar__inner">
        <a href="#top" className="navbar__brand" aria-label="SiteSightAI home">
          <BrandMark size={24} />
          <div className="navbar__wordmark">
            <span className="navbar__name">SiteSightAI</span>
            <span className="navbar__sub mono">Field Ops &amp; Delay Control</span>
          </div>
        </a>

        <nav className="navbar__links" aria-label="Primary navigation">
          <a href="#workspace">Workspace</a>
          <a href="#capabilities">Capabilities</a>
          <a href="#roles">Team Roles</a>
          <a href="#get-started">Access</a>
        </nav>

        <div className="navbar__actions">
          {isAuthenticated ? (
            <>
              <button type="button" className="btn btn-ghost" onClick={signOut}>
                Log out
              </button>
              <Link to={workspaceRoute} className="btn btn-primary">
                Open Workspace
              </Link>
            </>
          ) : (
            <>
              <Link to="/login" className="btn btn-ghost">
                Log in
              </Link>
              <Link to="/register" className="btn btn-primary">
                Register
              </Link>
            </>
          )}
        </div>

        <button
          type="button"
          className="navbar__toggle"
          aria-expanded={menuOpen}
          aria-label="Toggle navigation menu"
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          <MenuIcon />
        </button>
      </div>

      {menuOpen && (
        <div className="navbar__drawer">
          <div className="container navbar__drawer-inner">
            <a href="#workspace" onClick={() => setMenuOpen(false)}>
              Workspace Preview
            </a>
            <a href="#capabilities" onClick={() => setMenuOpen(false)}>
              Capabilities
            </a>
            <a href="#roles" onClick={() => setMenuOpen(false)}>
              Project Manager &amp; Site Engineer Roles
            </a>
            <div className="navbar__drawer-actions">
              {isAuthenticated ? (
                <>
                  <Link
                    to={workspaceRoute}
                    className="btn btn-primary"
                    onClick={() => setMenuOpen(false)}
                  >
                    Open Workspace
                  </Link>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      signOut();
                      setMenuOpen(false);
                    }}
                  >
                    Log out
                  </button>
                </>
              ) : (
                <>
                  <Link
                    to="/login"
                    className="btn btn-secondary"
                    onClick={() => setMenuOpen(false)}
                  >
                    Log in
                  </Link>
                  <Link
                    to="/register"
                    className="btn btn-primary"
                    onClick={() => setMenuOpen(false)}
                  >
                    Register
                  </Link>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </header>
  );
}
