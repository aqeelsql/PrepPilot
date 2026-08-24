import { Suspense } from 'react';
import InterviewSession from '../../../../pages-src/InterviewSession';

export default function Page() {
  return (
    <Suspense fallback={null}>
      <InterviewSession />
    </Suspense>
  );
}
