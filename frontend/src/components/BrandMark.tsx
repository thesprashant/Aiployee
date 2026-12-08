import React from 'react';

export const BrandMark: React.FC<{ size?: number }> = ({ size = 14 }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 14 14"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
  >
    <rect x="1.5" y="1.5" width="4.5" height="4.5" rx="1" stroke="#F4F5F8" strokeWidth="1.25" />
    <rect x="8" y="1.5" width="4.5" height="4.5" rx="1" stroke="#5E6AD2" strokeWidth="1.25" />
    <rect x="1.5" y="8" width="11" height="4.5" rx="1" stroke="#F4F5F8" strokeWidth="1.25" />
  </svg>
);

export const MsIcon: React.FC<{ name: string; className?: string }> = ({
  name,
  className = 'text-[17px]',
}) => (
  <span className={`material-symbols-outlined shrink-0 ${className}`} aria-hidden="true">
    {name}
  </span>
);
