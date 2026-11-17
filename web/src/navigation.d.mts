import type { DetailRoute, Page } from './types'
export type Location = { view: Page | 'capture'; query: string; page: number; route: DetailRoute | null }
export function parseLocation(search: string): Location
export function locationSearch(location: Location): string
