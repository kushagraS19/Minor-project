import { Link } from 'react-router-dom';
import siteHeroImg from '../../assets/site-hero.jpg';
import { BrandMark, CheckShieldIcon } from '../ui/Icons';
import './AuthLayout.css';

export function AuthLayout({
  eyebrow,
  title,
  subtitle,
  children,
  footer,
}) {
  return (
    <div className="auth-shell">
      <aside className="auth-aside" aria-label="SiteSightAI platform context">
        <div className="auth-aside__top">
          <Link to="/" className="auth-brand" aria-label="SiteSightAI home">
            <BrandMark size={24} />
            <div className="auth-brand__wordmark">
              <span className="auth-brand__name">SiteSightAI</span>
              <span className="auth-brand__sub mono">Field Ops &amp; Delay Control</span>
            </div>
          </Link>
        </div>

        <div className="auth-aside__body">
          <p className="serif-heading auth-aside__statement">
            Role-controlled access from field evidence capture to delay sign-off.
          </p>

          <figure className="auth-aside__photo-card">
            <img
              src={siteHeroImg}
              alt="Reinforced concrete commercial construction project monitored with SiteSightAI"
              className="auth-aside__photo"
            />
            <figcaption className="auth-aside__caption mono">
              <span>PRJ-104 · STRUCTURAL PROGRESS LOG</span>
              <span>GEOFENCE ENABLED</span>
            </figcaption>
          </figure>

          <ul className="auth-aside__points">
            <li>
              <CheckShieldIcon size={15} />
              <span>
                <strong>Project Managers:</strong> Manage schedules, confirm progress, and
                review delay diagnostics.
              </span>
            </li>
            <li>
              <CheckShieldIcon size={15} />
              <span>
                <strong>Site Engineers:</strong> Submit timestamped photos and videos with
                GPS verification.
              </span>
            </li>
          </ul>
        </div>

        <div className="auth-aside__footer mono">
          <span>Authentication UI Preview · No Backend Connected</span>
        </div>
      </aside>

      <main className="auth-main">
        <div className="auth-main__topbar">
          <Link to="/" className="auth-mobile-brand" aria-label="SiteSightAI home">
            <BrandMark size={20} />
            <span>SiteSightAI</span>
          </Link>
          <Link to="/" className="auth-back-link mono">
            ← Overview
          </Link>
        </div>

        <div className="auth-card-wrap">
          <div className="panel auth-card">
            <div className="auth-card__header">
              {eyebrow && (
                <div className="eyebrow">
                  <span className="eyebrow-dot" />
                  <span>{eyebrow}</span>
                </div>
              )}
              <h1 className="serif-heading auth-card__title">{title}</h1>
              {subtitle && <p className="auth-card__subtitle">{subtitle}</p>}
            </div>

            <div className="auth-card__body">{children}</div>

            {footer && <div className="auth-card__footer">{footer}</div>}
          </div>
        </div>
      </main>
    </div>
  );
}
