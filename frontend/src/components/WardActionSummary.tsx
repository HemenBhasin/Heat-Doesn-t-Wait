"use client";

import { useEffect, useState } from "react";
import { Sparkles } from "lucide-react";

interface WardSummary {
  summary: string;
  actions: string[];
  data_note: string;
}

interface Result {
  key: string;
  summary: WardSummary | null;
  error: string | null;
}

interface Props {
  wardId: number;
  wardName: string;
}

const BACKEND_DOWN =
  "Could not reach the backend. Make sure it is running (cd backend, then python app.py).";

export default function WardActionSummary({ wardId, wardName }: Props) {
  const key = `${wardId}|${wardName}`;
  const [result, setResult] = useState<Result | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ name: wardName });

    fetch(`/api/wards/${wardId}/summary?${params}`, { signal: controller.signal })
      .then(async (res) => {
        const body = await res.json().catch(() => null);
        if (!res.ok) throw new Error(body?.error ?? BACKEND_DOWN);
        return body as WardSummary;
      })
      .then((summary) => setResult({ key, summary, error: null }))
      .catch((err: Error) => {
        if (err.name === "AbortError") return;
        const message = err instanceof TypeError ? BACKEND_DOWN : err.message;
        setResult({ key, summary: null, error: message });
      });

    return () => controller.abort();
  }, [wardId, wardName, key]);

  // Only show a result that belongs to the ward currently open
  const current = result?.key === key ? result : null;

  return (
    <div className="drawer-commentary-box">
      <div className="commentary-head">
        <Sparkles className="w-3.5 h-3.5 text-[var(--hot)]" />
        <span>WHAT NEEDS TO BE DONE</span>
      </div>

      {!current && <p>Loading summary…</p>}
      {current?.error && <p>{current.error}</p>}
      {current?.summary && (
        <>
          <p>{current.summary.summary}</p>
          <ul className="mt-3 list-disc space-y-1.5 pl-4">
            {current.summary.actions.map((action) => (
              <li key={action}>{action}</li>
            ))}
          </ul>
          <p className="mt-3 text-xs opacity-70">{current.summary.data_note}</p>
        </>
      )}
    </div>
  );
}
