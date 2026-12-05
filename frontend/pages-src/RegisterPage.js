'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useAuth } from '../context/AuthContext';
import GoogleSignInButton from '../components/GoogleSignInButton';

const passwordChecks = (password) => ({
  length: password.length >= 8,
  upper: /[A-Z]/.test(password),
  lower: /[a-z]/.test(password),
  number: /[0-9]/.test(password),
});

const RegisterPage = () => {
  const [formData, setFormData] = useState({
    fullName: '',
    email: '',
    password: '',
    confirmPassword: '',
  });
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [localError, setLocalError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [success, setSuccess] = useState(false);
  const [verificationSent, setVerificationSent] = useState(false);

  const { register, googleLogin, isAuthenticated, clearError } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (isAuthenticated) router.replace('/dashboard');
    clearError();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated]);

  const checks = passwordChecks(formData.password);
  const passwordStrength = Object.values(checks).filter(Boolean).length;

  const strengthLabel = ['', 'Weak', 'Fair', 'Good', 'Strong'][passwordStrength];
  const strengthColor = ['', '#d94d2f', '#d79419', '#0c6bff', '#02a95c'][passwordStrength];

  const handleChange = (e) => {
    setFormData((prev) => ({ ...prev, [e.target.name]: e.target.value }));
    if (localError) setLocalError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLocalError('');

    if (!formData.fullName.trim()) return setLocalError('Full name is required.');
    if (formData.fullName.trim().length < 2) return setLocalError('Full name must be at least 2 characters.');
    if (!formData.email.trim()) return setLocalError('Email is required.');
    if (!/^\S+@\S+\.\S+$/.test(formData.email)) return setLocalError('Please enter a valid email address.');
    if (!formData.password) return setLocalError('Password is required.');
    if (!checks.length) return setLocalError('Password must be at least 8 characters.');
    if (!checks.upper || !checks.lower || !checks.number)
      return setLocalError('Password must contain uppercase, lowercase, and a number.');
    if (formData.password !== formData.confirmPassword)
      return setLocalError('Passwords do not match.');

    setIsSubmitting(true);
    const result = await register(formData.fullName.trim(), formData.email.trim(), formData.password);
    setIsSubmitting(false);

    if (result.success) {
      setVerificationSent(true);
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
      setSuccess(true);
      setTimeout(() => router.replace('/dashboard'), 1200);
    } else {
      setLocalError(result.message);
    }
  };

  return (
    <div className="auth-page auth-page--register">
      <Link href="/" className="auth-back">
        Back to home
      </Link>

      <div className="auth-shell auth-shell--single">
        <section className="auth-panel">
          <Link href="/" className="auth-brand">
            <span className="brand__mark">P</span>
            <span className="brand__name">PrepPilot</span>
          </Link>

          <div className="auth-panel__header">
            <p className="eyebrow">Create account</p>
            <h1>Start practicing for free</h1>
            <p>Set up your PrepPilot profile and begin building interview confidence today.</p>
          </div>

          {localError && (
            <div className="auth-alert auth-alert--error" role="alert">
              {localError}
            </div>
          )}

          {success && (
            <div className="auth-alert auth-alert--success" role="status">
              Signed in with Google. Redirecting to your dashboard...
            </div>
          )}

          {verificationSent ? (
            <div className="auth-alert auth-alert--success" role="status">
              Account created! Check <strong>{formData.email.trim()}</strong> for a verification link, then sign in.
            </div>
          ) : (
          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="fullName">Full name</label>
              <input
                id="fullName"
                name="fullName"
                type="text"
                className="form-input"
                placeholder="John Doe"
                value={formData.fullName}
                onChange={handleChange}
                autoComplete="name"
                disabled={isSubmitting}
              />
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="email">Email address</label>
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
              <label className="form-label" htmlFor="password">Password</label>
              <div className="form-input-wrap">
                <input
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  className="form-input form-input--with-toggle"
                  placeholder="Min. 8 characters"
                  value={formData.password}
                  onChange={handleChange}
                  autoComplete="new-password"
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

              {formData.password && (
                <div className="password-strength">
                  <div className="strength-bar">
                    {[1, 2, 3, 4].map((level) => (
                      <div
                        key={level}
                        className="strength-segment"
                        style={{
                          background: passwordStrength >= level ? strengthColor : '#e6eee9',
                        }}
                      />
                    ))}
                  </div>
                  <span className="strength-label" style={{ color: strengthColor }}>
                    {strengthLabel}
                  </span>
                </div>
              )}

              {formData.password && (
                <div className="password-checks">
                  {[
                    { key: 'length', label: 'At least 8 characters' },
                    { key: 'upper', label: 'One uppercase letter' },
                    { key: 'lower', label: 'One lowercase letter' },
                    { key: 'number', label: 'One number' },
                  ].map(({ key, label }) => (
                    <div key={key} className={`check-item ${checks[key] ? 'check-item--pass' : ''}`}>
                      <span>{checks[key] ? 'Pass' : 'Need'}</span> {label}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="confirmPassword">Confirm password</label>
              <div className="form-input-wrap">
                <input
                  id="confirmPassword"
                  name="confirmPassword"
                  type={showConfirm ? 'text' : 'password'}
                  className={`form-input form-input--with-toggle ${
                    formData.confirmPassword &&
                    formData.password !== formData.confirmPassword
                      ? 'form-input--error'
                      : ''
                  }`}
                  placeholder="Re-enter password"
                  value={formData.confirmPassword}
                  onChange={handleChange}
                  autoComplete="new-password"
                  disabled={isSubmitting}
                />
                <button
                  type="button"
                  className="form-toggle"
                  onClick={() => setShowConfirm((p) => !p)}
                  tabIndex={-1}
                >
                  {showConfirm ? 'Hide' : 'Show'}
                </button>
              </div>
              {formData.confirmPassword && formData.password !== formData.confirmPassword && (
                <p className="form-error-text">Passwords do not match</p>
              )}
            </div>

            <p className="auth-terms">
              By creating an account, you agree to PrepPilot's Terms of Service and Privacy Policy.
            </p>

            <button
              type="submit"
              className={`auth-btn ${isSubmitting ? 'auth-btn--loading' : ''}`}
              disabled={isSubmitting || success}
            >
              {isSubmitting ? (
                <>
                  <span className="btn-spinner" />
                  Creating account...
                </>
              ) : (
                'Create account'
              )}
            </button>
          </form>
          )}

          {!verificationSent && (
            <>
              <div className="auth-divider"><span>or</span></div>
              <GoogleSignInButton onCredential={handleGoogleCredential} disabled={isSubmitting || success} />
            </>
          )}

          <p className="auth-switch">
            Already have an account? <Link href="/login">Sign in</Link>
          </p>
        </section>
      </div>
    </div>
  );
};

export default RegisterPage;
