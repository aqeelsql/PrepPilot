'use client';

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import api from '../../../config/api';

const AdminLoginPage = () => {
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [notAuthorized, setNotAuthorized] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError('');
    setNotAuthorized(false);
    setSubmitting(true);
    try {
      // Admin login reuses the one existing auth endpoint — there is no
      // separate admin login API. Role is enforced server-side afterwards.
      // Stored under adminToken/adminUser, never token/user: an admin
      // session must stay a separate entity from any regular user session
      // open in the same browser, even for the same account.
      const loginResponse = await api.post('/auth/login', { email, password });
      const { token, user } = loginResponse.data;
      localStorage.setItem('adminToken', token);
      localStorage.setItem('adminUser', JSON.stringify(user));

      await api.get('/admin/me');
      router.replace('/admin');
    } catch (err) {
      if (err.response?.status === 403) {
        setNotAuthorized(true);
      } else if (err.response?.status === 401) {
        setError(err.response?.data?.message || 'Invalid email or password.');
      } else {
        setError(err.response?.data?.message || 'Unable to reach the server.');
      }
      if (err.response?.status === 403) {
        // Logged in successfully but not an admin — don't leave them signed
        // in to the admin area under a token nobody verified for this screen.
        localStorage.removeItem('adminToken');
        localStorage.removeItem('adminUser');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="admin-login">
      <form className="admin-login__card" onSubmit={handleSubmit}>
        <h1>Admin Console</h1>
        <p>Sign in with an administrator account.</p>

        {error && <div className="admin-error-banner">{error}</div>}
        {notAuthorized && <div className="admin-not-authorized">This account does not have admin access.</div>}

        <label htmlFor="admin-email">Email</label>
        <input id="admin-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" />

        <label htmlFor="admin-password">Password</label>
        <input
          id="admin-password"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          autoComplete="current-password"
        />

        <button type="submit" className="admin-button" disabled={submitting}>
          {submitting ? 'Signing in...' : 'Sign in'}
        </button>
      </form>
    </div>
  );
};

export default AdminLoginPage;
