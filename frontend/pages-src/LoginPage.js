'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useAuth } from '../context/AuthContext';
import GoogleSignInButton from '../components/GoogleSignInButton';

const LoginPage = () => {
  const [formData, setFormData] = useState({ email: '', password: '' });
  const [showPassword, setShowPassword] = useState(false);
  const [localError, setLocalError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [resendState, setResendState] = useState('idle'); // idle | sending | sent

  const { login, googleLogin, resendVerification, isAuthenticated, clearError } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();

  const from = searchParams.get('from') || '/dashboard';

  useEffect(() => {
    if (isAuthenticated) router.replace(from);
    clearError();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated, from]);

  const handleChange = (e) => {
    setFormData((prev) => ({ ...prev, [e.target.name]: e.target.value }));
    if (localError) setLocalError('');
    setResendState('idle');
  };

  const needsVerification = /verify your email/i.test(localError);

  const handleResend = async () => {
    setResendState('sending');
    await resendVerification(formData.email.trim());
    setResendState('sent');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLocalError('');

    if (!formData.email.trim()) return setLocalError('Email is required.');
    if (!formData.password) return setLocalError('Password is required.');

    setIsSubmitting(true);
    const result = await login(formData.email.trim(), formData.password);
    setIsSubmitting(false);

    if (result.success) {
      router.replace(from);
    } else {
      setLocalError(result.message);
    }
  };

  const handleGoogleCredential = async (idToken) => {
    setLocalError('');
    setIsSubmitting(true);
    const result = await googleLogin(idToken);
    setIsSubmitting(false);
    if (result.success) {
      router.replace(from);
    } else {
      setLocalError(result.message);
    }
  };

  return (
    <div className="auth-page">
      <Link href="/" className="auth-back">
        Back to home
      </Link>

      <div className="auth-shell">
        <section className="auth-panel">
          <Link href="/" className="auth-brand">
            <span className="brand__mark">P</span>
            <span className="brand__name">PrepPilot</span>
          </Link>

          <div className="auth-panel__header">
            <p className="eyebrow">Welcome back</p>
            <h1>Sign in to continue practicing</h1>
            <p>Open your dashboard, resume interview prep, and keep your readiness moving forward.</p>
          </div>

          {localError && (
            <div className="auth-alert auth-alert--error" role="alert">
              {localError}
              {needsVerification && (
                <button type="button" className="auth-alert__action" onClick={handleResend} disabled={resendState !== 'idle'}>
                  {resendState === 'sent' ? 'Verification email sent' : resendState === 'sending' ? 'Sending...' : 'Resend verification email'}
                </button>
              )}
            </div>
          )}

          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="email">
                Email address
              </label>
              <input
                id="email"
                name="email"
                type="email"
                className="form-input"
                placeholder="you@example.com"
                value={formData.email}
                onChange={handleChange}
                autoComplete="email"
                disabled={isSubmitting}
              />
            </div>

            <div className="form-group">
              <div className="form-label-row">
                <label className="form-label" htmlFor="password">
                  Password
                </label>
                <span className="form-hint">Forgot password?</span>
              </div>
              <div className="form-input-wrap">
                <input
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  className="form-input form-input--with-toggle"
                  placeholder="Enter your password"
                  value={formData.password}
                  onChange={handleChange}
                  autoComplete="current-password"
                  disabled={isSubmitting}
                />
                <button
                  type="button"
                  className="form-toggle"
                  onClick={() => setShowPassword((p) => !p)}
                  tabIndex={-1}
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
            </div>

            <button
              type="submit"
              className={`auth-btn ${isSubmitting ? 'auth-btn--loading' : ''}`}
              disabled={isSubmitting}
            >
              {isSubmitting ? (
                <>
                  <span className="btn-spinner" />
                  Signing in...
                </>
              ) : (
                'Sign in'
              )}
            </button>
          </form>

          <div className="auth-divider"><span>or</span></div>
          <GoogleSignInButton onCredential={handleGoogleCredential} disabled={isSubmitting} />

          <p className="auth-switch">
            New to PrepPilot? <Link href="/register">Create a free account</Link>
          </p>
        </section>

        <aside className="auth-story">
          <img
            src="https://images.unsplash.com/photo-1552664730-d307ca884978?auto=format&fit=crop&w=900&q=80"
            alt="A professional team preparing for a meeting"
          />
          <div className="auth-story__content">
            <p className="eyebrow">Practice dashboard</p>
            <h2>Your preparation stays in one clear place.</h2>
            <div className="auth-story__stats">
              <div>
                <strong>10+</strong>
                <span>signals tracked</span>
              </div>
              <div>
                <strong>2</strong>
                <span>practice modes</span>
              </div>
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
};

export default LoginPage;
