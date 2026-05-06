import React, { useEffect } from 'react';

const Toast = ({ toast, onClose }) => {
  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(onClose, 3000);
    return () => clearTimeout(timer);
  }, [toast, onClose]);

  if (!toast) return null;

  return (
    <div className={`toast toast--${toast.type || 'info'}`}>
      <strong>{toast.title || (toast.type === 'error' ? 'Error' : 'Success')}</strong>
      <span>{toast.message}</span>
      <button onClick={onClose} aria-label="Close notification">x</button>
    </div>
  );
};

export default Toast;
