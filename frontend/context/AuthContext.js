'use client';

import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import api from '../config/api';

const AuthContext = createContext(null);

const authErrorMessage = (err, fallback) => {
  if (!err.response) {
    if (err.code === 'ECONNABORTED') {
      return 'Backend request timed out. Make sure the Flask server and MongoDB are running.';
    }
    return 'Cannot reach backend server. Start Flask with "py run.py" in the backend folder.';
  }
  return err.response?.data?.message || fallback;
};

const getStoredUser = () => {
  if (typeof window === 'undefined') return null;
  const storedUser = localStorage.getItem('user') || localStorage.getItem('prepPilot_user');
  return storedUser ? JSON.parse(storedUser) : null;
};

const getStoredToken = () => {
  if (typeof window === 'undefined') return null;
  return localStorage.getItem('token') || localStorage.getItem('prepPilot_token');
};

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(getStoredUser);
  const [token, setToken] = useState(getStoredToken);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  // Server-rendered HTML always sees no localStorage, so starting
  // isAuthenticated true/false based on token/user directly would mismatch
  // the client's first hydration pass (real values, since the browser
  // already has localStorage by then) — a classic Next.js hydration error.
  // `mounted` starts false on every render pass (server and client alike)
  // and only flips true after mount, so the very first client render still
  // matches the server; isAuthenticated becomes accurate one tick later.
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  const clearError = () => setError(null);

  // Load user from token on mount
  const loadUser = useCallback(async () => {
    const savedToken = localStorage.getItem('token') || localStorage.getItem('prepPilot_token');
    if (!savedToken) {
      setLoading(false);
      return;
    }
    try {
      const response = await api.get('/auth/me');
      if (response.data.success) {
        setUser(response.data.user);
        localStorage.setItem('user', JSON.stringify(response.data.user));
      }
    } catch (err) {
      if ((localStorage.getItem('token') || localStorage.getItem('prepPilot_token')) === savedToken) {
        localStorage.removeItem('token');
        localStorage.removeItem('user');
        localStorage.removeItem('prepPilot_token');
        localStorage.removeItem('prepPilot_user');
        setToken(null);
        setUser(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadUser();
  }, [loadUser]);

  const register = async (fullName, email, password) => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.post('/auth/register', { fullName, email, password });
      // No token/user yet — the account is unverified until the email link
      // is clicked (see verifyEmail below).
      return { success: true, message: response.data.message, verificationRequired: response.data.verificationRequired };
    } catch (err) {
      const message = authErrorMessage(err, 'Registration failed. Please try again.');
      setError(message);
      return { success: false, message };
    } finally {
      setLoading(false);
    }
  };

  const login = async (email, password) => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.post('/auth/login', { email, password });
      const { token: newToken, user: newUser } = response.data;
      localStorage.setItem('token', newToken);
      localStorage.setItem('user', JSON.stringify(newUser));
      localStorage.setItem('prepPilot_token', newToken);
      setToken(newToken);
      setUser(newUser);
      return { success: true, message: response.data.message };
    } catch (err) {
      const message = authErrorMessage(err, 'Login failed. Please try again.');
      setError(message);
      return { success: false, message };
    } finally {
      setLoading(false);
    }
  };

  const googleLogin = async (idToken) => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.post('/auth/google', { idToken });
      const { token: newToken, user: newUser } = response.data;
      localStorage.setItem('token', newToken);
      localStorage.setItem('user', JSON.stringify(newUser));
      localStorage.setItem('prepPilot_token', newToken);
      setToken(newToken);
      setUser(newUser);
      return { success: true, message: response.data.message };
    } catch (err) {
      const message = authErrorMessage(err, 'Google sign-in failed. Please try again.');
      setError(message);
      return { success: false, message };
    } finally {
      setLoading(false);
    }
  };

  const verifyEmail = async (token) => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.post('/auth/verify-email', { token });
      const { token: newToken, user: newUser } = response.data;
      localStorage.setItem('token', newToken);
      localStorage.setItem('user', JSON.stringify(newUser));
      localStorage.setItem('prepPilot_token', newToken);
      setToken(newToken);
      setUser(newUser);
      return { success: true, message: response.data.message };
    } catch (err) {
      const message = authErrorMessage(err, 'Verification failed. Please try again.');
      setError(message);
      return { success: false, message };
    } finally {
      setLoading(false);
    }
  };

  const resendVerification = async (email) => {
    try {
      const response = await api.post('/auth/resend-verification', { email });
      return { success: true, message: response.data.message };
    } catch (err) {
      return { success: false, message: authErrorMessage(err, 'Could not resend the verification email.') };
    }
  };

  const logout = async () => {
    try {
      await api.post('/auth/logout');
    } catch (_) {}
    localStorage.removeItem('token');
    localStorage.removeItem('user');
    localStorage.removeItem('prepPilot_token');
    localStorage.removeItem('prepPilot_user');
    setToken(null);
    setUser(null);
  };

  const updateUser = (updates) => {
    setUser((currentUser) => {
      const nextUser = { ...(currentUser || {}), ...(updates || {}) };
      localStorage.setItem('user', JSON.stringify(nextUser));
      localStorage.setItem('prepPilot_user', JSON.stringify(nextUser));
      return nextUser;
    });
  };

  const isAuthenticated = mounted && !!token && !!user;

  return (
    <AuthContext.Provider
      value={{
        user, token, loading, error, isAuthenticated,
        register, login, googleLogin, verifyEmail, resendVerification, logout, updateUser, clearError,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within AuthProvider');
  return context;
};

export default AuthContext;
