// Bound both response headers and body reads, including calls with a navigation signal.
const REQUEST_TIMEOUT_MS = 8000;

export class SaveLimit extends Error {
  constructor(header: string | null) {
    const seconds = Number(header);
    const when =
      Number.isSafeInteger(seconds) && seconds > 0
        ? "in " + seconds + (seconds === 1 ? " second" : " seconds")
        : "shortly";
    super("Local save limit reached. Retry " + when + " to confirm this save.");
  }
}

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const deadline = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
  const signal = options?.signal
    ? AbortSignal.any([options.signal, deadline])
    : deadline;
  const response = await fetch("/api/" + path, { ...options, signal });
  if (options?.method === "POST" && response.status === 429)
    throw new SaveLimit(response.headers.get("Retry-After"));
  if (!response.ok) throw new Error("Request failed");
  return response.json();
}
