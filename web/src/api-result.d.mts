export function formatApiError(detail: unknown, fallback: string): string
export function ensureProcessSuccess<T extends {errors?: unknown[]}>(result: T): T
export function collectPages<T>(fetchPage: (offset: number, limit: number) => Promise<T[]>): Promise<T[]>
