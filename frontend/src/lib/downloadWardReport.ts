const BACKEND_DOWN =
  "Could not reach the backend. Make sure it is running (cd backend, then python app.py).";

/** Downloads the generated report for a ward as a .txt file. */
export async function downloadWardReport(wardId: number, wardName: string): Promise<void> {
  const params = new URLSearchParams({ name: wardName });

  let res: Response;
  try {
    res = await fetch(`/api/wards/${wardId}/report.txt?${params}`);
  } catch {
    throw new Error(BACKEND_DOWN);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.error ?? BACKEND_DOWN);
  }

  const blob = await res.blob();
  const safeName = wardName.trim().replace(/[^A-Za-z0-9]+/g, "_");
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `Ward_${wardId}_${safeName}_Report.txt`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
