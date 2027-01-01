import type { ApiError } from '../types/api';

const TOKEN_KEY = 'cyberimmune_token';
const USER_KEY = 'cyberimmune_user';

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredSession(token: string, userJson: string): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, userJson);
}

export function clearStoredSession(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export function getStoredUserRaw(): string | null {
  return localStorage.getItem(USER_KEY);
}

export class HttpApiError extends Error {
  status: number;
  code: string;
  traceId?: string;
  details?: Record<string, any>;

  constructor(status: number, body: ApiError) {
    super(body.message || `HTTP ${status}`);
    this.status = status;
    this.code = body.code || `HTTP_${status}`;
    this.traceId = body.trace_id;
    this.details = body.details;
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  if (options.body && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    let errBody: ApiError = { code: `HTTP_${res.status}`, message: res.statusText };
    try {
      errBody = await res.json();
    } catch {
      // ignore parse failure
    }
    if (res.status === 401 && path !== '/api/v1/auth/login') {
      clearStoredSession();
      if (window.location.pathname !== '/login') {
        window.location.href = '/login';
      }
    }
    throw new HttpApiError(res.status, errBody);
  }

  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    return (await res.json()) as T;
  }
  return (await res.text()) as unknown as T;
}

export async function apiRequestText(path: string, options: RequestInit = {}): Promise<string> {
  return apiRequest<string>(path, options);
}

export async function downloadTextFile(path: string, filename: string): Promise<void> {
  const text = await apiRequest<string>(path);
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
