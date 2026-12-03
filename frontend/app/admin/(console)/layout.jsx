'use client';

import AdminAuthGuard from '../../../components/admin/AdminAuthGuard';

export default function AdminConsoleLayout({ children }) {
  return <AdminAuthGuard>{children}</AdminAuthGuard>;
}
