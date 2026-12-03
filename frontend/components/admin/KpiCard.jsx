import React from 'react';

const KpiCard = ({ label, value, hint }) => (
  <article className="admin-kpi-card">
    <span>{label}</span>
    <strong>{value === null || value === undefined ? '—' : value}</strong>
    {hint && <em>{hint}</em>}
  </article>
);

export default KpiCard;
