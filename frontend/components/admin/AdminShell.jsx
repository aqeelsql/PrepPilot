'use client';

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import NavLink from '../NavLink';

const NAV_ITEMS = [
  { label: 'Overview', path: '/admin' },
  { label: 'Users', path: '/admin/users' },
  { label: 'Sessions', path: '/admin/sessions' },
  { label: 'Questions', path: '/admin/questions' },
  { label: 'AI Usage', path: '/admin/ai-usage' },
  { label: 'Scoring Config', path: '/admin/scoring-config' },
  { label: 'System', path: '/admin/system' },
  { label: 'Audit Log', path: '/admin/audit-log' },
];

const logout = () => {
  // Only the admin's own session — a regular user session open in the
  // same browser (even the same account) must be unaffected.
  localStorage.removeItem('adminToken');
  localStorage.removeItem('adminUser');
};

const AdminShell = ({ admin, children }) => {
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);

  const handleLogout = () => {
    logout();
    router.replace('/admin/login');
  };

  return (
    <div className="admin-shell">
      <aside className={`admin-sidebar${menuOpen ? ' admin-sidebar--open' : ''}`}>
        <div className="admin-sidebar__logo">
          <span>A</span>
          PrepPilot Admin
        </div>
        <nav className="admin-nav">
          {NAV_ITEMS.map((item) => (
            <NavLink key={item.path} to={item.path} onClick={() => setMenuOpen(false)}>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="admin-sidebar__footer">
          <strong style={{ display: 'block', color: 'var(--a-text)' }}>{admin?.fullName || 'Administrator'}</strong>
          {admin?.email}
        </div>
      </aside>

      <div className="admin-main">
        <header className="admin-topbar">
          <button type="button" className="admin-menu-toggle" onClick={() => setMenuOpen((value) => !value)} aria-label="Toggle menu">
            <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
              <line x1="2" y1="5" x2="16" y2="5" />
              <line x1="2" y1="9" x2="16" y2="9" />
              <line x1="2" y1="13" x2="16" y2="13" />
            </svg>
          </button>
          <h1>PrepPilot Admin Console</h1>
          <div className="admin-topbar__actions">
            <span>{admin?.email}</span>
            <button type="button" className="admin-logout" onClick={handleLogout}>
              Logout
            </button>
          </div>
        </header>
        <main className="admin-content">{children}</main>
      </div>
    </div>
  );
};

export default AdminShell;
