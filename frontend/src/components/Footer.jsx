import { BrandMark } from './ui/Icons';
import './Footer.css';

export function Footer() {
  return (
    <footer className="footer">
      <div className="container footer__grid">
        <div className="footer__brand">
          <div className="footer__logo">
            <BrandMark size={20} />
            <span>SiteSightAI</span>
          </div>
          <p className="footer__tagline">
            AI-assisted construction progress monitoring, geofenced site evidence
            management, and deterministic delay tracking platform.
          </p>
        </div>

        <div className="footer__col">
          <h4 className="mono footer__heading">Platform</h4>
          <ul>
            <li>
              <a href="#workspace">Project Workspace</a>
            </li>
            <li>
              <a href="#capabilities">Schedule &amp; Milestones</a>
            </li>
            <li>
              <a href="#capabilities">Geofenced Evidence</a>
            </li>
            <li>
              <a href="#capabilities">Delay Diagnostics</a>
            </li>
          </ul>
        </div>

        <div className="footer__col">
          <h4 className="mono footer__heading">Roles</h4>
          <ul>
            <li>
              <a href="#roles">Project Manager</a>
            </li>
            <li>
              <a href="#roles">Site Engineer</a>
            </li>
            <li>
              <a href="#workspace">Progress Authority</a>
            </li>
          </ul>
        </div>
      </div>

      <div className="container footer__bottom">
        <span className="mono">SiteSightAI · Construction Operations Software</span>
        <span className="mono">Frontend Preview Build</span>
      </div>
    </footer>
  );
}
