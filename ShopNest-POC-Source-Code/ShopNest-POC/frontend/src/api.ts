import type { Actor } from './types';

export async function apiFetch<T>(
  path: string,
  actor: Actor,
  options: RequestInit = {}
): Promise<{ status: number; data: T }> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-ShopNest-Role': actor.role,
    'X-ShopNest-Actor': actor.id,
    ...(options.headers as Record<string, string> | undefined),
  };
  if (actor.token) {
    headers['Authorization'] = `Bearer ${actor.token}`;
  }
  const res = await fetch(path, { ...options, headers });
  const data = await res.json();
  return { status: res.status, data };
}
