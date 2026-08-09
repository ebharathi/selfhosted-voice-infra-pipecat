import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";

const SECTIONS = [
  { to: "squads", label: "Squads" },
  { to: "tools", label: "Tools" },
  { to: "twilio", label: "Twilio" },
];

export default function OrgShell() {
  const { orgId } = useParams();
  const navigate = useNavigate();
  const [org, setOrg] = useState(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    setOrg(null);
    api.getOrganization(orgId).then(setOrg);
  }, [orgId]);

  useEffect(() => {
    function onDocClick(e) {
      if (menuRef.current && !menuRef.current.contains(e.target)) setMenuOpen(false);
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  async function logout() {
    await api.logout().catch(() => {});
    navigate("/login", { replace: true });
  }

  return (
    <div className="app-shell">
      <div className="sidebar">
        <div className="org-switcher" ref={menuRef}>
          <button className="org-switcher-button" onClick={() => setMenuOpen((v) => !v)}>
            <span>{org?.name || "…"}</span>
            <span className="caret">▾</span>
          </button>
          {menuOpen && (
            <div className="org-switcher-menu">
              <Link to="/" onClick={() => setMenuOpen(false)}>
                Organizations
              </Link>
              <button className="danger" onClick={logout}>
                Sign out
              </button>
            </div>
          )}
        </div>
        <nav>
          {SECTIONS.map((s) => (
            <NavLink key={s.to} to={s.to} className={({ isActive }) => (isActive ? "active" : "")}>
              {s.label}
            </NavLink>
          ))}
        </nav>
      </div>
      <div className="main">
        <Outlet />
      </div>
    </div>
  );
}
