import { useState } from 'react';
import { BrandMark, MenuIcon } from './ui/Icons';
import './Navbar.css';

export function Navbar() {
  const [menuOpen, setMenuOpen] = useState(false);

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
          <a href="#workspace" className="btn btn-ghost">
            Live Model
          </a>
          <a href="#get-started" className="btn btn-primary">
            Request Workspace
          </a>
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
            <a
              href="#get-started"
              className="btn btn-primary"
              onClick={() => setMenuOpen(false)}
            >
              Request Workspace
            </a>
          </div>
        </div>
      )}
    </header>
  );
}
