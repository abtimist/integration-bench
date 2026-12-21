// Bound both response headers and body reads, including calls with a navigation signal.
const REQUEST_TIMEOUT_MS = 8000;

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const deadline = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
  const signal = options?.signal
    ? AbortSignal.any([options.signal, deadline])
    : deadline;
  const response = await fetch("/api/" + path, { ...options, signal });
  if (!response.ok) throw new Error("Request failed");
  return response.json();
}
