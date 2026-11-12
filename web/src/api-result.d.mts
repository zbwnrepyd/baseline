export function formatApiError(detail: unknown, fallback: string): string
export function ensureProcessSuccess<T extends {errors?: unknown[]}>(result: T): T
