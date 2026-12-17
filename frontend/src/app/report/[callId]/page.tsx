import { Suspense } from "react";

import { ReportView } from "@/components/ReportView";

// The call id is only known at request time, so the scorecard renders inside Suspense (Cache Components).
export default function ReportPage() {
  return (
    <Suspense fallback={null}>
      <ReportView />
    </Suspense>
  );
}
