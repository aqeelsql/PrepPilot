'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import api from '../../config/api';
import AdminShell from './AdminShell';

// Separate from the regular user's token (see config/api.js) — an admin
// session is its own entity, not shared with any regular user session.
const getToken = () => (typeof window !== 'undefined' ? localStorage.getItem('adminToken') : null);

const AdminAuthGuard = ({ children }) => {
  const router = useRouter();
  const [state, setState] = useState({ checked: false, admin: null, forbidden: false });

  useEffect(() => {
    let cancelled = false;
    const token = getToken();
    if (!token) {
      router.replace('/admin/login');
      return undefined;
    }

    api
      .get('/admin/me')
      .then((response) => {
        if (cancelled) return;
        setState({ checked: true, admin: response.data, forbidden: false });
      })
      .catch((error) => {
        if (cancelled) return;
        if (error.response?.status === 403) {
          setState({ checked: true, admin: null, forbidden: true });
        } else {
          // 401 (expired/invalid) is already redirected by the axios
          // interceptor; this covers the brief window before it fires.
          router.replace('/admin/login');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [router]);

  if (!state.checked) return null;

  if (state.forbidden) {
    return (
      <div className="admin-login">
        <div className="admin-login__card">
          <h1>Not authorized</h1>
          <p>Your account doesn't have admin access. Your regular PrepPilot session is unaffected.</p>
          <div className="admin-not-authorized">This area is restricted to administrators.</div>
          <button type="button" className="admin-button" style={{ marginTop: 16, width: '100%' }} onClick={() => router.push('/dashboard')}>
            Back to PrepPilot
          </button>
          <button
            type="button"
            className="admin-button admin-button--ghost"
            style={{ marginTop: 10, width: '100%' }}
            onClick={() => router.push('/admin/login')}
          >
            Try a different admin account
          </button>
        </div>
      </div>
    );
  }

  return <AdminShell admin={state.admin}>{children}</AdminShell>;
};

export default AdminAuthGuard;
