'use client';

import { useEffect, useState } from 'react';
import { useRouter, usePathname } from 'next/navigation';
import AppLayout from '../../components/AppLayout';

export default function ProtectedLayout({ children }) {
  const router = useRouter();
  const pathname = usePathname();
  const [checked, setChecked] = useState(false);
  const [authorized, setAuthorized] = useState(false);

  useEffect(() => {
    const token = localStorage.getItem('token') || localStorage.getItem('prepPilot_token');
    if (!token) {
      router.replace(`/login?from=${encodeURIComponent(pathname)}`);
      setAuthorized(false);
    } else {
      setAuthorized(true);
    }
    setChecked(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  if (!checked || !authorized) {
    return null;
  }

  return <AppLayout>{children}</AppLayout>;
}
