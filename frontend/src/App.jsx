import { Navbar } from './components/Navbar';
import { HeroSection } from './components/HeroSection';
import { WorkspacePreviewSection } from './components/WorkspacePreviewSection';
import { CapabilitiesSection } from './components/CapabilitiesSection';
import { CallToActionSection } from './components/CallToActionSection';
import { Footer } from './components/Footer';

export function App() {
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

export default App;
