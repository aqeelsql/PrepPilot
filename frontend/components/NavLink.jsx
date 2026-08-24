'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const NavLink = ({ to, href, className, children, ...props }) => {
  const pathname = usePathname();
  const target = to || href;
  const isActive = pathname === target;
  const resolvedClassName =
    typeof className === 'function'
      ? className({ isActive })
      : className !== undefined
      ? className
      : isActive
      ? 'active'
      : undefined;

  return (
    <Link href={target} className={resolvedClassName} {...props}>
      {children}
    </Link>
  );
};

export default NavLink;
