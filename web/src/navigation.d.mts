import type { DetailRoute, Page, LibraryFilters, LibraryNavigation } from './types'
export type Location = { view: Page | 'capture'; query: string; page: number; filters?: LibraryFilters; route: DetailRoute | null }
export function parseLocation(search: string): Location
export function locationSearch(location: Location): string
export function updateLibraryLocation(location: Location, patch: LibraryNavigation): Location
export function libraryBrowseParams(view: Page, query: string, filters: LibraryFilters, page: number): LibraryFilters & { query: string; limit: number; offset: number }
