export type Asset = {
  id: string
  project_id: string
  original_name: string
  media_type: 'image' | 'video' | 'audio' | 'source'
  mime_type: string
  size_bytes: number
  url: string
  created_at?: string
  tags?: string[]
  shared?: boolean
  browse_project_id?: string
}

export type ReviewNote = {
  id: string
  project_id: string
  scene_id: string | null
  deliverable_id: string | null
  asset_id: string | null
  scene_title: string
  text: string
  created_at: string
}

export type DeliverableStatus = 'draft' | 'ready_for_review' | 'revision_requested' | 'approved'

export type DeliverableRecord = {
  id: string
  format: 'rayvidz-deliverable'
  schema_version: '1.0'
  project_id: string
  scene_id: string | null
  version: number
  agent: string
  tool: string
  status: DeliverableStatus
  description: string
  source_asset_ids: string[]
  output_asset_ids: string[]
  audio_asset_ids: string[]
  metadata: Record<string, unknown>
  created_at: string
}

export type HubOverview = {
  project_count: number
  pending_review_count: number
  active_job_count: number
  job_counts: Record<string, number>
  recent_projects: Project[]
  recent_jobs: Array<Job & { project_name: string }>
  recent_exports: Array<Job & { project_name: string }>
  recent_deliverables: DeliverableRecord[]
}

export type StorageFile = { path: string; bytes: number }
export type StorageCleanupGroup = {
  job_id: string
  project_id: string
  project_name: string
  job_status: 'failed' | 'cancelled' | 'completed'
  reason: string
  bytes: number
  file_count: number
  files: StorageFile[]
}
export type StorageReport = {
  read_only: true
  total_bytes: number
  file_count: number
  categories: Array<{ name: string; bytes: number; file_count: number }>
  projects: Array<{ id: string; name: string; bytes: number; file_count: number }>
  jobs: Array<{ id: string; project_id: string; project_name: string; kind: string; status: Job['status']; name: string; bytes: number; file_count: number }>
  cleanup_candidates: StorageCleanupGroup[]
  candidate_bytes: number
  duplicate_assets: Array<{ paths: string[]; bytes_each: number; possible_duplicate_bytes: number }>
  duplicate_asset_bytes: number
}

export type Scene = {
  id: string
  project_id: string
  asset_id: string | null
  title: string
  narration: string
  duration: number
  sort_order: number
}

export type Job = {
  id: string
  project_id: string
  kind?: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  progress: number
  message: string
  output_name: string | null
  download_url: string | null
  captions_url: string | null
  error: string | null
  created_at: string
}

export type LyricsCue = {
  line1: string
  line2: string
  start: number
  end: number
}

export type LyricsDraft = {
  source_asset_id: string | null
  background_asset_id: string | null
  aspect_ratio: string
  text_position: 'lower-third' | 'screen-center'
  lyrics_box_x: number
  lyrics_box_y: number
  lyrics_box_width: number
  lyrics_box_height: number
  font_color: string
  outline_color: string
  audio_enhancement: boolean
  bass_gain_db: number
  lyrics_text: string
  timed_text: string
  duration: number
  cues: LyricsCue[]
  updated_at: string
}

export type LyricsSyncCue = LyricsCue & {
  matched_words: number
  total_words: number
  confidence: number
  status: 'matched' | 'low-confidence'
}

export type LyricsSyncResult = {
  model: string
  language: string
  duration: number
  matched_cues: number
  cues: LyricsSyncCue[]
}

export type LyricsCleanupResult = {
  model: string
  transcript_model: string
  transcript_language: string
  cleaned_lyrics: string[]
  added_lyrics: string[]
  addition_evidence: string[]
  removed_labels: string[]
  review_notes: string[]
}

export type SubtitleCue = {
  text: string
  start: number
  end: number
  confidence: number
}

export type SubtitleTranscriptionResult = {
  model: string
  language: string
  duration: number
  cues: SubtitleCue[]
  sourceAssetId?: string
}

export type SubtitleDraft = {
  source_asset_id: string | null
  language: string
  cues: SubtitleCue[]
  updated_at: string
}

export type Project = {
  id: string
  name: string
  topic: string
  script: string
  aspect_ratio: string
  transition: 'fade' | 'cut'
  burn_subtitles: boolean
  created_at: string
  updated_at: string
  assets?: Asset[]
  scenes?: Scene[]
  jobs?: Job[]
}

export type Health = { ok: boolean; ffmpeg: boolean; hardware_encoding?: boolean; ollama_models: string[] }
export type Models = { available: boolean; models: string[] }
export type AuthStatus = { auth_required: boolean; authenticated: boolean }

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, { credentials: 'same-origin', ...init })
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const body = await response.json()
      message = body.detail || message
    } catch {
      // Keep the readable status when a response has no JSON body.
    }
    throw new Error(message)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function json(data: unknown): RequestInit {
  return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}

export function patchJson(data: unknown): RequestInit {
  return { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function formatDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' }).format(new Date(value))
}
