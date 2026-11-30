import { useCallback, useEffect, useState } from "react";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { getHealth, type BackendHealth } from "./api/health";
import DevicesPage from "./pages/DevicesPage";
import "./App.css";

function HealthBadge() {
  const [health, setHealth] = useState<BackendHealth | null>(null);
  const [error, setError] = useState(false);

  const refreshHealth = useCallback(async () => {
    try {
      setHealth(await getHealth());
      setError(false);
    } catch {
      setHealth(null);
      setError(true);
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
    const intervalId = window.setInterval(() => void refreshHealth(), 30_000);
    return () => window.clearInterval(intervalId);
  }, [refreshHealth]);

  const status =
    health?.status === "ok" ? "online" : error ? "offline" : "checking";
  const label =
    status === "online"
      ? "Backend connected"
      : status === "offline"
        ? "Backend unavailable"
        : "Checking backend";

  return (
    <span className={`health-badge health-badge--${status}`} role="status">
      <span className="health-badge__dot" aria-hidden="true" />
      {label}
    </span>
  );
}

function DashboardPage() {
  return (
    <main className="page">
      <div className="page-heading">
        <p className="eyebrow">NETWORK OPERATIONS</p>
        <h1>Overview</h1>
        <p className="page-description">
          Keep an eye on your network and manage registered devices.
        </p>
      </div>
      <section className="welcome-card" aria-labelledby="welcome-heading">
        <div>
          <p className="eyebrow">NETPULSE MONITORING</p>
          <h2 id="welcome-heading">Your network, at a glance.</h2>
          <p>
            Add devices, review their status, and keep your inventory up to date.
          </p>
        </div>
        <NavLink className="button button--primary" to="/devices">
          Manage devices
        </NavLink>
      </section>
    </main>
  );
}

function NotFoundPage() {
  return (
    <main className="page">
      <div className="empty-state">
        <h1>Page not found</h1>
        <p>The page you requested doesn’t exist.</p>
        <NavLink to="/">Return to overview</NavLink>
      </div>
    </main>
  );
}

function AppLayout() {
  return (
    <div className="app-shell">
      <header className="site-header">
        <NavLink className="brand" to="/" aria-label="NetPulse overview">
          <span className="brand-mark" aria-hidden="true">
            N
          </span>
          <span>NetPulse</span>
        </NavLink>
        <nav className="primary-nav" aria-label="Main navigation">
          <NavLink to="/" end>
            Overview
          </NavLink>
          <NavLink to="/devices">Devices</NavLink>
        </nav>
        <HealthBadge />
      </header>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/devices" element={<DevicesPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
      <footer className="site-footer">
        <span>NetPulse</span>
        <span>Network visibility, without the noise.</span>
      </footer>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppLayout />
    </BrowserRouter>
  );
}
