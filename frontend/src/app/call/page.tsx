import { Suspense } from "react";

import { CallStudio } from "@/components/CallStudio";

// The studio reads ?mode=&scenario=&level=&topic=&prompt= from the URL, so it renders inside Suspense.
export default function CallPage() {
  return (
    <Suspense fallback={null}>
      <CallStudio />
    </Suspense>
  );
}
