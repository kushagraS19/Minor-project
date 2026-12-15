import { ArrowRightIcon } from './ui/Icons';
import './CallToActionSection.css';

export function CallToActionSection() {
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
          <a href="#workspace" className="btn btn-accent">
            <span>Review Interactive Table</span>
            <ArrowRightIcon />
          </a>
          <a href="#capabilities" className="btn cta-btn-outline">
            Explore Platform Modules
          </a>
        </div>
      </div>
    </section>
  );
}
