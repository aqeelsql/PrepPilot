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

// Request interceptor - attach JWT token
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token') || localStorage.getItem('prepPilot_token');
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
    const currentToken = localStorage.getItem('token') || localStorage.getItem('prepPilot_token');
    const isAuthFormRequest = requestUrl.includes('/auth/login') || requestUrl.includes('/auth/register');
    const isAdminArea = window.location.pathname.startsWith('/admin');
    const isPublicAuthPage =
      window.location.pathname === '/login' || window.location.pathname === '/register' || window.location.pathname === '/admin/login';

    if (error.response?.status === 401 && !isAuthFormRequest) {
      if (!requestToken || requestToken === currentToken) {
        localStorage.removeItem('prepPilot_token');
        localStorage.removeItem('prepPilot_user');
        localStorage.removeItem('token');
        localStorage.removeItem('user');
      }
      // A 403 (valid, active, non-admin token) must NOT redirect or clear
      // the token here — that's the admin guard's "Not authorized" case,
      // not an expired/invalid session.
      if (!isPublicAuthPage) window.location.href = isAdminArea ? '/admin/login' : '/login';
    }
    return Promise.reject(error);
  }
);

export default api;
