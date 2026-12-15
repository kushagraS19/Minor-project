import { Navigate } from 'react-router-dom';
import { CallToActionSection } from '../components/CallToActionSection';
import { CapabilitiesSection } from '../components/CapabilitiesSection';
import { Footer } from '../components/Footer';
import { HeroSection } from '../components/HeroSection';
import { Navbar } from '../components/Navbar';
import { WorkspacePreviewSection } from '../components/WorkspacePreviewSection';
import { useAuthSession } from '../hooks/useAuthSession';
import { getDefaultRouteForRole } from '../services/apiClient';

export function LandingPage() {
  const { user, isAuthenticated, loadingUser } = useAuthSession();

  if (loadingUser) {
    return null;
  }

  if (isAuthenticated) {
    return <Navigate to={getDefaultRouteForRole(user?.role)} replace />;
  }

  return (
    <div className="app-shell">
      <Navbar />
      <main>
        <HeroSection />
        <WorkspacePreviewSection />
        <CapabilitiesSection />
        <CallToActionSection />
      </main>
      <Footer />
    </div>
  );
}
