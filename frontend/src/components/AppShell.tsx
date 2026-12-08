import { useEffect, useState } from "react";
import {
  BarChart3,
  Compass,
  Leaf,
  Menu,
  Plus,
  X,
} from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { getReviewQueue } from "../lib/api";

const navigation = [
  { to: "/", label: "Explore", icon: Compass, end: true },
  { to: "/review", label: "Review", icon: null, end: false },
  { to: "/insights", label: "Insights", icon: BarChart3, end: false },
];

export function AppShell() {
  const [reviewCount, setReviewCount] = useState<number | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();

  useEffect(() => {
    setMobileOpen(false);
    getReviewQueue()
      .then(({ total }) => setReviewCount(total))
      .catch(() => setReviewCount(null));
  }, [location.pathname]);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="site-header">
        <div className="site-header__inner">
          <NavLink
            aria-label="CampusFlow home"
            className="brand"
            to="/"
            onClick={() => setMobileOpen(false)}
          >
            <span className="brand__mark" aria-hidden="true">
              <Leaf size={17} strokeWidth={2.25} />
            </span>
            <span className="brand__name">campusflow</span>
          </NavLink>

          <nav
            aria-label="Main navigation"
            className={`main-nav${mobileOpen ? " main-nav--open" : ""}`}
          >
            {navigation.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                className={({ isActive }) =>
                  `main-nav__link${isActive ? " is-active" : ""}`
                }
                end={end}
                to={to}
                onClick={() => setMobileOpen(false)}
              >
                {Icon && <Icon aria-hidden="true" size={16} />}
                <span>{label}</span>
                {label === "Review" && reviewCount !== null && reviewCount > 0 && (
                  <span className="nav-count" aria-label={`${reviewCount} pending`}>
                    {reviewCount}
                  </span>
                )}
              </NavLink>
            ))}
            <NavLink
              className="main-nav__mobile-submit"
              to="/submit"
              onClick={() => setMobileOpen(false)}
            >
              <Plus aria-hidden="true" size={16} />
              Add announcement
            </NavLink>
          </nav>

          <div className="site-header__actions">
            {reviewCount === null && (
              <span className="service-state" role="status">
                Local service unavailable
              </span>
            )}
            <NavLink className="button button--primary header-submit" to="/submit">
              <Plus aria-hidden="true" size={16} />
              <span>Add announcement</span>
            </NavLink>
            <button
              aria-expanded={mobileOpen}
              aria-label={mobileOpen ? "Close navigation" : "Open navigation"}
              className="mobile-menu-button"
              onClick={() => setMobileOpen((open) => !open)}
              type="button"
            >
              {mobileOpen ? <X size={20} /> : <Menu size={20} />}
            </button>
          </div>
        </div>
      </header>
      <main id="main-content">
        <Outlet />
      </main>
      <footer className="site-footer">
        <div className="site-footer__inner">
          <span className="footer-brand">
            <Leaf aria-hidden="true" size={14} /> CampusFlow
          </span>
          <span>Campus events, gathered with care.</span>
          <NavLink to="/insights">About the pipeline</NavLink>
        </div>
      </footer>
    </div>
  );
}
