'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useAuth } from '../context/AuthContext';

const VerifyEmailPage = () => {
  const [status, setStatus] = useState('verifying'); // verifying | success | error
  const [message, setMessage] = useState('');
  const { verifyEmail } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const ran = useRef(false);

  useEffect(() => {
    if (ran.current) return;
    ran.current = true;
    const token = searchParams.get('token');
    if (!token) {
      setStatus('error');
      setMessage('This verification link is missing its token.');
      return;
    }
    verifyEmail(token).then((result) => {
      if (result.success) {
        setStatus('success');
        setTimeout(() => router.replace('/dashboard'), 1500);
      } else {
        setStatus('error');
        setMessage(result.message);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="auth-page">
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
            <p className="eyebrow">Email verification</p>
            <h1>
              {status === 'verifying' && 'Verifying your email...'}
              {status === 'success' && "You're verified!"}
              {status === 'error' && 'Verification failed'}
            </h1>
          </div>

          {status === 'success' && (
            <div className="auth-alert auth-alert--success" role="status">
              Redirecting to your dashboard...
            </div>
          )}

          {status === 'error' && (
            <>
              <div className="auth-alert auth-alert--error" role="alert">
                {message}
              </div>
              <p className="auth-switch">
                <Link href="/login">Back to sign in</Link>
              </p>
            </>
          )}
        </section>
      </div>
    </div>
  );
};

export default VerifyEmailPage;
