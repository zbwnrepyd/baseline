import type { CaptureInput } from '../types'

export type CaptureDraft = { text: string; title: string; sourceUrl: string; forceText: boolean; pdf?: File }
export function singleUrl(text: string): string | null
export function captureInput(draft: CaptureDraft): CaptureInput | null
export function sameDraft(a: CaptureDraft, b: CaptureDraft): boolean
