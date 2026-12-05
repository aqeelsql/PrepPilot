import axios from 'axios';

const API_BASE_URL =
  process.env.NODE_ENV === 'development'
    ? '/api'
    : process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:5001/api';

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 30000,
});

// Admin and regular-user sessions are separate entities with separate
// localStorage keys (adminToken/adminUser vs token/user) — logging into or
// out of the admin console must never affect a regular user session open
// in the same browser (or vice versa), even if it's literally the same
// account signing into both.
const isAdminRequest = (url = '') => url.includes('/admin');

// Request interceptor - attach the token for the request's own area.
api.interceptors.request.use(
  (config) => {
    const token = isAdminRequest(config.url)
      ? localStorage.getItem('adminToken')
      : localStorage.getItem('token') || localStorage.getItem('prepPilot_token');
    if (token) config.headers.Authorization = `Bearer ${token}`;
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor - handle auth errors
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const requestUrl = error.config?.url || '';
    const requestToken = error.config?.headers?.Authorization?.replace('Bearer ', '');
    const isAuthFormRequest = requestUrl.includes('/auth/login') || requestUrl.includes('/auth/register');
    const isAdminCall = isAdminRequest(requestUrl);
    const currentToken = isAdminCall
      ? localStorage.getItem('adminToken')
      : localStorage.getItem('token') || localStorage.getItem('prepPilot_token');
    const isPublicAuthPage =
      window.location.pathname === '/login' || window.location.pathname === '/register' || window.location.pathname === '/admin/login';

    if (error.response?.status === 401 && !isAuthFormRequest) {
      if (!requestToken || requestToken === currentToken) {
        if (isAdminCall) {
          localStorage.removeItem('adminToken');
          localStorage.removeItem('adminUser');
        } else {
          localStorage.removeItem('prepPilot_token');
          localStorage.removeItem('prepPilot_user');
          localStorage.removeItem('token');
          localStorage.removeItem('user');
        }
      }
      // A 403 (valid, active, non-admin token) must NOT redirect or clear
      // the token here — that's the admin guard's "Not authorized" case,
      // not an expired/invalid session.
      if (!isPublicAuthPage) window.location.href = isAdminCall ? '/admin/login' : '/login';
    }
    return Promise.reject(error);
  }
);

export default api;
