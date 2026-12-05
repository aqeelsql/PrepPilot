'use client';

import React, { useEffect, useRef } from 'react';

const SCRIPT_SRC = 'https://accounts.google.com/gsi/client';
const CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID;

let scriptPromise = null;
const loadGoogleScript = () => {
  if (scriptPromise) return scriptPromise;
  scriptPromise = new Promise((resolve, reject) => {
    if (window.google?.accounts?.id) return resolve();
    const script = document.createElement('script');
    script.src = SCRIPT_SRC;
    script.async = true;
    script.onload = resolve;
    script.onerror = reject;
    document.head.appendChild(script);
  });
  return scriptPromise;
};

/** Renders Google's own "Sign in with Google" button and hands the resulting
 * ID token to `onCredential`. No-op (renders nothing) when
 * NEXT_PUBLIC_GOOGLE_CLIENT_ID isn't set, so local setups without it are
 * unaffected. */
const GoogleSignInButton = ({ onCredential, disabled }) => {
  const divRef = useRef(null);

  useEffect(() => {
    if (!CLIENT_ID || disabled) return;
    let cancelled = false;
    loadGoogleScript().then(() => {
      if (cancelled || !divRef.current) return;
      window.google.accounts.id.initialize({
        client_id: CLIENT_ID,
        callback: (response) => onCredential(response.credential),
      });
      window.google.accounts.id.renderButton(divRef.current, {
        theme: 'outline',
        size: 'large',
        width: 320,
        text: 'continue_with',
      });
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [disabled]);

  if (!CLIENT_ID) return null;

  return <div ref={divRef} className="google-signin-btn" />;
};

export default GoogleSignInButton;
