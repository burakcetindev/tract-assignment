import { useEffect, useState } from "react";

export async function readJson(url, options) {
  const response = await fetch(url, { cache: "no-store", ...options });
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw new Error("The report service is unavailable. Try refreshing.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? "Request failed");
  return data;
}

export function reportUrl(params) {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value));
  return `/api/reports?${query}`;
}

export function useResource(url, revision = 0) {
  const key = `${url}:${revision}`;
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    readJson(url, { signal: controller.signal }).then(
      data => { if (!controller.signal.aborted) setResult({ key, url, data }); },
      error => { if (!controller.signal.aborted) setResult({ key, error: error.message }); },
    );
    return () => controller.abort();
  }, [url, key]);
  if (result?.key === key) return result;
  return { pending: Boolean(url), data: result?.url === url ? result.data : undefined };
}
