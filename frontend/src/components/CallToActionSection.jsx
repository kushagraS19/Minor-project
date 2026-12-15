import { Link } from 'react-router-dom';
import { useAuthSession } from '../hooks/useAuthSession';
import { getDefaultRouteForRole } from '../services/apiClient';
import { ArrowRightIcon } from './ui/Icons';
import './CallToActionSection.css';

export function CallToActionSection() {
  const { user, isAuthenticated } = useAuthSession();
  const workspaceRoute = getDefaultRouteForRole(user?.role);

  return (
    <section id="get-started" className="cta-section">
      <div className="container cta-panel">
        <div className="cta-panel__copy">
          <div className="eyebrow cta-eyebrow">
            <span className="eyebrow-dot" />
            <span>Workspace Readiness</span>
          </div>
          <h2 className="serif-heading cta-panel__title">
            Bring verifiable field progress to your active construction schedules.
          </h2>
          <p className="cta-panel__text">
            Standardize site photo submissions, GPS verification, deterministic progress
            tracking, and delay accountability across project managers and field engineers.
          </p>
        </div>

        <div className="cta-panel__actions">
          {isAuthenticated ? (
            <>
              <Link to={workspaceRoute} className="btn btn-accent">
                <span>Open Workspace</span>
                <ArrowRightIcon />
              </Link>
              <a href="#workspace" className="btn cta-btn-outline">
                Review Interactive Table
              </a>
            </>
          ) : (
            <>
              <Link to="/register" className="btn btn-accent">
                <span>Register</span>
                <ArrowRightIcon />
              </Link>
              <Link to="/login" className="btn cta-btn-outline">
                Log in
              </Link>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
