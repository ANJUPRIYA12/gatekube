import type { Metadata } from "next";

import { QualityView } from "@/components/QualityView";
import { loadQuality } from "@/lib/load-quality";

export const metadata: Metadata = { title: "Quality — gatekube" };

export default async function QualityPage() {
  const data = await loadQuality();
  return (
    <>
      <h1>Quality</h1>
      <p className="muted">
        The latest evaluation results, copied from the result files when this site was built.
        Every number below is from a result file; anything not in a file is shown as &quot;not
        measured&quot;. A release is blocked if these get worse than the live version.
      </p>
      <QualityView data={data} />
    </>
  );
}
