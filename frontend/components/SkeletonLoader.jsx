import React from 'react';

const SkeletonLoader = ({ rows = 4, className = '' }) => (
  <div className={`skeleton-stack ${className}`}>
    {Array.from({ length: rows }).map((_, index) => (
      <div className="skeleton-card" key={index}>
        <span />
        <span />
        <span />
      </div>
    ))}
  </div>
);

export default SkeletonLoader;
