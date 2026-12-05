import { Suspense } from 'react';
import VerifyEmailPage from '../../pages-src/VerifyEmailPage';

export default function Page() {
  return (
    <Suspense fallback={null}>
      <VerifyEmailPage />
    </Suspense>
  );
}
