'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import api from '../../../../config/api';
import DataTable from '../../../../components/admin/DataTable';
import ConfirmDialog from '../../../../components/admin/ConfirmDialog';
import Toast from '../../../../components/Toast';

const AdminUsersPage = () => {
  const router = useRouter();
  const [result, setResult] = useState({ items: [], total: 0, page: 1, totalPages: 1 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [role, setRole] = useState('');
  const [status, setStatus] = useState('');
  const [sort, setSort] = useState('-createdAt');
  const [pendingAction, setPendingAction] = useState(null); // { type, user }

  const load = useCallback(() => {
    setLoading(true);
    api
      .get('/admin/users', { params: { page, limit: 20, search, role, status, sort } })
      .then((response) => {
        setResult(response.data);
        setError('');
      })
      .catch((err) => setError(err.response?.data?.message || 'Unable to load users.'))
      .finally(() => setLoading(false));
  }, [page, search, role, status, sort]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    setPage(1);
  }, [search, role, status]);

  const runAction = async () => {
    if (!pendingAction) return;
    const { type, user } = pendingAction;
    try {
      if (type === 'promote') await api.patch(`/admin/users/${user.id}`, { role: 'admin' });
      if (type === 'demote') await api.patch(`/admin/users/${user.id}`, { role: 'user' });
      if (type === 'enable') await api.patch(`/admin/users/${user.id}`, { isActive: true });
      if (type === 'disable') await api.patch(`/admin/users/${user.id}`, { isActive: false });
      if (type === 'delete') await api.delete(`/admin/users/${user.id}`);
      setToast({ type: 'success', message: 'Done.' });
      load();
    } catch (err) {
      setToast({ type: 'error', message: err.response?.data?.message || 'Action failed.' });
    } finally {
      setPendingAction(null);
    }
  };

  const columns = [
    { key: 'fullName', label: 'Name', sortable: true },
    { key: 'email', label: 'Email', sortable: true },
    {
      key: 'role',
      label: 'Role',
      render: (row) => <span className={`admin-badge ${row.role === 'admin' ? 'admin-badge--success' : 'admin-badge--muted'}`}>{row.role}</span>,
    },
    {
      key: 'isActive',
      label: 'Status',
      render: (row) => (
        <span className={`admin-badge ${row.isActive ? 'admin-badge--success' : 'admin-badge--danger'}`}>
          {row.isActive ? 'Active' : 'Disabled'}
        </span>
      ),
    },
    { key: 'createdAt', label: 'Joined', sortable: true, render: (row) => (row.createdAt ? new Date(row.createdAt).toLocaleDateString() : '—') },
    {
      key: 'actions',
      label: 'Actions',
      render: (row) => (
        <div className="admin-table-actions" onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            className="admin-link-button"
            onClick={() => setPendingAction({ type: row.role === 'admin' ? 'demote' : 'promote', user: row })}
          >
            {row.role === 'admin' ? 'Demote' : 'Promote'}
          </button>
          <button
            type="button"
            className="admin-link-button"
            onClick={() => setPendingAction({ type: row.isActive ? 'disable' : 'enable', user: row })}
          >
            {row.isActive ? 'Disable' : 'Enable'}
          </button>
          <button type="button" className="admin-link-button" style={{ color: 'var(--a-danger)' }} onClick={() => setPendingAction({ type: 'delete', user: row })}>
            Delete
          </button>
        </div>
      ),
    },
  ];

  const dialogCopy = {
    promote: { title: 'Promote to admin?', message: `${pendingAction?.user?.email} will gain full admin access.`, confirmLabel: 'Promote' },
    demote: { title: 'Remove admin access?', message: `${pendingAction?.user?.email} will lose admin access.`, confirmLabel: 'Demote', danger: true },
    enable: { title: 'Enable account?', message: `${pendingAction?.user?.email} will be able to log in again.`, confirmLabel: 'Enable' },
    disable: { title: 'Disable account?', message: `${pendingAction?.user?.email} will be logged out and unable to log in.`, confirmLabel: 'Disable', danger: true },
    delete: { title: 'Delete user?', message: `${pendingAction?.user?.email} will be soft-deleted (disabled and hidden from normal use).`, confirmLabel: 'Delete', danger: true },
  };

  return (
    <div>
      <Toast toast={toast} onClose={() => setToast(null)} />
      <div className="admin-page-header">
        <div>
          <h1>Users</h1>
          <p>{result.total} total users.</p>
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={result.items}
        rowKey={(row) => row.id}
        loading={loading}
        error={error}
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search by name or email"
        filters={
          <>
            <select value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="">All roles</option>
              <option value="admin">Admin</option>
              <option value="user">User</option>
            </select>
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>
              <option value="active">Active</option>
              <option value="disabled">Disabled</option>
            </select>
          </>
        }
        sort={sort}
        onSortChange={setSort}
        page={result.page}
        totalPages={result.totalPages}
        total={result.total}
        onPageChange={setPage}
        onRowClick={(row) => router.push(`/admin/users/${row.id}`)}
        emptyMessage="No users match these filters."
      />

      <ConfirmDialog
        open={Boolean(pendingAction)}
        title={pendingAction ? dialogCopy[pendingAction.type].title : ''}
        message={pendingAction ? dialogCopy[pendingAction.type].message : ''}
        confirmLabel={pendingAction ? dialogCopy[pendingAction.type].confirmLabel : 'Confirm'}
        danger={pendingAction ? Boolean(dialogCopy[pendingAction.type].danger) : false}
        onCancel={() => setPendingAction(null)}
        onConfirm={runAction}
      />
    </div>
  );
};

export default AdminUsersPage;
