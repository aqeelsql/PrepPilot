import React from 'react';

const ConfirmDialog = ({ open, title, message, confirmLabel = 'Confirm', danger = false, busy = false, onConfirm, onCancel }) => {
  if (!open) return null;
  return (
    <div className="admin-dialog-overlay" role="dialog" aria-modal="true" aria-labelledby="admin-dialog-title">
      <div className="admin-dialog">
        <h3 id="admin-dialog-title">{title}</h3>
        <p>{message}</p>
        <div className="admin-dialog__actions">
          <button type="button" className="admin-button admin-button--ghost" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button type="button" className={`admin-button${danger ? ' admin-button--danger' : ''}`} onClick={onConfirm} disabled={busy}>
            {busy ? 'Working...' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
};

export default ConfirmDialog;
