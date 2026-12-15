import siteHeroImg from '../assets/site-hero.jpg';
import { ArrowRightIcon, CheckShieldIcon, PinIcon } from './ui/Icons';
import './HeroSection.css';

export function HeroSection() {
  return (
    <section id="top" className="hero">
      <div className="container hero__grid">
        <div className="hero__content">
          <div className="eyebrow">
            <span className="eyebrow-dot" />
            <span>Construction Operations &amp; Progress Control</span>
          </div>

          <h1 className="serif-heading hero__title">
            Schedule precision grounded in real site evidence.
          </h1>

          <p className="hero__lead">
            SiteSightAI connects field photo and video submissions, GPS geofence
            verification, deterministic progress aggregation, and rule-based delay
            diagnostics inside one structured workspace for project managers and
            site engineers.
          </p>

          <div className="hero__actions">
            <a href="#workspace" className="btn btn-primary">
              <span>Inspect Live Workspace</span>
              <ArrowRightIcon />
            </a>
            <a href="#roles" className="btn btn-secondary">
              Compare PM &amp; Engineer Workflows
            </a>
          </div>

          <dl className="hero__specs">
            <div className="hero__spec-item">
              <dt className="mono">Progress Authority</dt>
              <dd>Deterministic component rules with manager override</dd>
            </div>
            <div className="hero__spec-item">
              <dt className="mono">Field Capture</dt>
              <dd>Timestamped media checked against site geofence</dd>
            </div>
            <div className="hero__spec-item">
              <dt className="mono">Delay Audit</dt>
              <dd>Schedule variance backed by project-scoped records</dd>
            </div>
          </dl>
        </div>

        <div className="hero__visual">
          <figure className="panel hero__frame">
            <div className="hero__frame-header mono">
              <span>PRJ-104 · NORTHGATE COMMERCIAL BLOCK B</span>
              <span className="status-badge status-badge--verified">
                <PinIcon size={11} />
                Geofence Active
              </span>
            </div>

            <div className="hero__photo-wrap">
              <img
                src={siteHeroImg}
                alt="Multi-story reinforced concrete commercial building under construction with tower crane"
                className="hero__photo"
              />
            </div>

            <figcaption className="hero__telemetry">
              <div className="hero__metric">
                <span className="hero__metric-label mono">Baseline Expected</span>
                <span className="hero__metric-value tabular">64.5%</span>
              </div>
              <div className="hero__metric">
                <span className="hero__metric-label mono">Verified Actual</span>
                <span className="hero__metric-value tabular">58.2%</span>
              </div>
              <div className="hero__metric">
                <span className="hero__metric-label mono">Delay Signal</span>
                <span className="status-badge status-badge--at_risk">
                  AT RISK · +3d
                </span>
              </div>
              <div className="hero__metric hero__metric--note">
                <CheckShieldIcon size={14} />
                <span>5 components verified · East-wing slab shoring flagged</span>
              </div>
            </figcaption>
          </figure>
        </div>
      </div>
    </section>
  );
}
