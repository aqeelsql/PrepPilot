import React, { useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const navItems = [
  { label: 'Dashboard', path: '/dashboard' },
  { label: 'Start Interview', path: '/interview/setup' },
  { label: 'History', path: '/history' },
  { label: 'Insights', path: '/insights' },
  { label: 'Settings', path: '/settings/profile' },
];

const titleMap = {
  '/dashboard': 'Dashboard',
  '/interview/setup': 'Start Interview',
  '/interview/mode': 'Choose Mode',
  '/interview/session': 'Live Interview',
  '/history': 'Interview History',
  '/insights': 'Weakness Insights',
  '/settings/profile': 'Settings',
  '/settings/resume': 'Settings',
  '/settings/security': 'Settings',
};

const getInitials = (user) => {
  const name = user?.name || user?.fullName || `${user?.firstName || ''} ${user?.lastName || ''}`.trim();
  return name
    ? name.split(' ').filter(Boolean).map((part) => part[0]).join('').slice(0, 2).toUpperCase()
    : 'PP';
};

const getAvatarUrl = (user) => user?.avatarUrl || user?.profilePicture || user?.avatar;

const UserAvatar = ({ user, className = '', button = false, ...props }) => {
  const Component = button ? 'button' : 'div';
  const avatarUrl = getAvatarUrl(user);
  return (
    <Component
      className={`avatar ${className}`.trim()}
      {...(button ? { type: 'button' } : {})}
      {...props}
    >
      {avatarUrl ? <img src={avatarUrl} alt="" /> : getInitials(user)}
    </Component>
  );
};

const AppLayout = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  let savedUser = null;
  try {
    savedUser = JSON.parse(localStorage.getItem('user') || 'null');
  } catch (_) {
    savedUser = null;
  }
  const parsedUser = user || savedUser;
  const name = parsedUser?.name || parsedUser?.fullName || `${parsedUser?.firstName || ''} ${parsedUser?.lastName || ''}`.trim() || 'PrepPilot User';
  const email = parsedUser?.email || 'candidate@preppilot.ai';
  const credits = parsedUser?.aiCredits ?? 47;
  const pageTitle =
    titleMap[location.pathname] ||
    (location.pathname.includes('/summary')
      ? 'Interview Summary'
      : location.pathname.includes('/report')
        ? 'Performance Report'
        : 'PrepPilot');

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  const openProfile = () => {
    setNotificationsOpen(false);
    navigate('/settings/profile');
  };

  return (
    <div className="app-shell">
      <aside className="app-sidebar">
        <div className="sidebar-logo">
          <span className="sidebar-logo__mark">P</span>
          <span>PrepPilot</span>
        </div>

        <nav className="sidebar-nav">
          {navItems.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              className={({ isActive }) => `sidebar-link ${isActive ? 'sidebar-link--active' : ''}`}
            >
              <span>{item.label.slice(0, 1)}</span>
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="credit-pill">
          <span>AI</span>
          Credits: {credits}
        </div>

        <div className="sidebar-user">
          <UserAvatar user={parsedUser} />
          <div>
            <strong>{name}</strong>
            <span>{email}</span>
          </div>
        </div>

        <button className="logout-button" onClick={handleLogout}>
          Logout
        </button>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <div>
            <h1>{pageTitle}</h1>
          </div>
          <div className="topbar-actions">
            <div className="notification-wrap">
              <button
                className={`icon-button notification-button ${notificationsOpen ? 'is-active' : ''}`}
                aria-label="Notifications"
                aria-expanded={notificationsOpen}
                onClick={() => setNotificationsOpen((value) => !value)}
              >
                <span className="bell-icon" aria-hidden="true" />
              </button>
              {notificationsOpen && (
                <div className="notification-popover" role="dialog" aria-label="Notifications">
                  <div className="notification-popover__header">
                    <strong>Notifications</strong>
                    <span>New</span>
                  </div>
                  <button type="button" className="notification-item" onClick={() => navigate('/interview/setup')}>
                    <strong>Ready to practice?</strong>
                    <span>Start a new interview session from your setup page.</span>
                  </button>
                  <button type="button" className="notification-item" onClick={() => navigate('/insights')}>
                    <strong>Insights updated</strong>
                    <span>Review your latest improvement areas and trends.</span>
                  </button>
                </div>
              )}
            </div>
            <UserAvatar
              user={parsedUser}
              button
              className="avatar--small avatar-button"
              aria-label="Open profile"
              onClick={openProfile}
            />
          </div>
        </header>

        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
};

export default AppLayout;
