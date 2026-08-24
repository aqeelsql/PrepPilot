import { Suspense } from 'react';
import LoginPage from '../../pages-src/LoginPage';

export default function Page() {
  return (
    <Suspense fallback={null}>
      <LoginPage />
    </Suspense>
  );
}
