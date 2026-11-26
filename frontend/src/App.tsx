import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type FormEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { api, formatBytes, formatDate, json, patchJson, type Asset, type AuthStatus, type DeliverableRecord, type DeliverableStatus, type Health, type HubOverview, type Job, type LyricsCleanupResult, type LyricsCue, type LyricsDraft, type LyricsSyncResult, type Project, type ReviewNote, type Scene, type StorageReport, type SubtitleTranscriptionResult } from './api'
import { SubtitleEditor } from './SubtitleEditor'
import { GpuSharingPanel } from './GpuSharingPanel'
import { GLBModelViewer } from './GLBModelViewer'

function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true as const }
  const marks: Record<string, ReactNode> = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></>,
    plus: <><path d="M12 5v14M5 12h14"/></>,
    film: <><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4m-4 6h4m10-6h4m-4 6h4"/></>,
    spark: <><path d="m12 3 1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3Z"/><path d="m19 15 .9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15Z"/></>,
    upload: <><path d="M12 16V4m-4 4 4-4 4 4"/><path d="M4 16v4h16v-4"/></>,
    download: <><path d="M12 4v12m-4-4 4 4 4-4"/><path d="M4 18v3h16v-3"/></>,
    play: <><path d="m9 6 10 6-10 6V6Z"/></>,
    clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
    trash: <><path d="M4 7h16M10 11v6m4-6v6M5 7l1 14h12l1-14M9 7V4h6v3"/></>,
    image: <><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></>,
    audio: <><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></>,
    arrow: <><path d="M5 12h14m-6-6 6 6-6 6"/></>,
    back: <><path d="M19 12H5m6 6-6-6 6-6"/></>,
    close: <><path d="m18 6-12 12M6 6l12 12"/></>,
    check: <><path d="m5 12 4 4L19 6"/></>,
    menu: <><path d="M4 6h16M4 12h16M4 18h16"/></>,
    layers: <><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/></>,
    chevUp: <><path d="m7 14 5-5 5 5"/></>,
    chevDown: <><path d="m7 10 5 5 5-5"/></>,
    wand: <><path d="m15 4 5 5M4 20 17 7M6 8l2 2m-3 3 2 2m8-8 2-2"/><path d="m18 15 1 2 2 1-2 1-1 2-1-2-2-1 2-1 1-2Z"/></>,
    more: <><circle cx="5" cy="12" r="1" fill="currentColor"/><circle cx="12" cy="12" r="1" fill="currentColor"/><circle cx="19" cy="12" r="1" fill="currentColor"/></>,
  }
  return <svg {...common}>{marks[name] || marks.film}</svg>
}

function formatStorageSize(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GiB`
  return formatBytes(bytes)
}

type LyricsBox = { x: number; y: number; width: number; height: number }
type CreativeScriptRecord = {
  id: string
  project_id: string
  parent_script_id: string | null
  version: number
  status: 'draft' | 'approved'
  title: string
  model: string
  brief: { duration_seconds: number; auto_duration: boolean; fps: number }
  script: Record<string, unknown>
}
type CreativeScriptsResponse = { scripts: CreativeScriptRecord[] }
type CreativeScriptResponse = { script_record: CreativeScriptRecord; preview?: string; frame_count?: number; fps?: number }

const DEFAULT_LYRICS_BOX: LyricsBox = { x: 17, y: 30, width: 66, height: 54 }

function App() {
  const [projects, setProjects] = useState<Project[]>([])
  const [hubOverview, setHubOverview] = useState<HubOverview | null>(null)
  const [storageReport, setStorageReport] = useState<StorageReport | null>(null)
  const [libraryAssets, setLibraryAssets] = useState<Array<Asset & { project_name: string }>>([])
  const [libraryQuery, setLibraryQuery] = useState('')
  const [libraryType, setLibraryType] = useState('')
  const [libraryProjectId, setLibraryProjectId] = useState('')
  const [libraryTargetProjectId, setLibraryTargetProjectId] = useState('')
  const [libraryLoading, setLibraryLoading] = useState(false)
  const [project, setProject] = useState<Project | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [models, setModels] = useState<string[]>([])
  const [model, setModel] = useState('')
  const [activeSceneId, setActiveSceneId] = useState('')
  const [selectedReviewAssetId, setSelectedReviewAssetId] = useState('')
  const [reviewNotes, setReviewNotes] = useState<ReviewNote[]>([])
  const [reviewDraft, setReviewDraft] = useState('')
  const [reviewSceneId, setReviewSceneId] = useState('')
  const [reviewDeliverableId, setReviewDeliverableId] = useState('')
  const [reviewAssetId, setReviewAssetId] = useState('')
  const [deliverables, setDeliverables] = useState<DeliverableRecord[]>([])
  const [compareLeftId, setCompareLeftId] = useState('')
  const [compareRightId, setCompareRightId] = useState('')
  const [storageSelection, setStorageSelection] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [authRequired, setAuthRequired] = useState(false)
  const [authEnabled, setAuthEnabled] = useState(false)
  const [authToken, setAuthToken] = useState('')
  const [authSubmitting, setAuthSubmitting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [creativeBusy, setCreativeBusy] = useState('')
  const [creativeRecord, setCreativeRecord] = useState<CreativeScriptRecord | null>(null)
  const [creativeProjectId, setCreativeProjectId] = useState('')
  const [creativeScriptJson, setCreativeScriptJson] = useState('')
  const [creativeDurationMode, setCreativeDurationMode] = useState<'auto' | 'manual'>('auto')
  const [creativeDurationSeconds, setCreativeDurationSeconds] = useState(30)
  const [creativePreviewSeconds, setCreativePreviewSeconds] = useState(3)
  const [creativeRevision, setCreativeRevision] = useState('')
  const [creativeStoryboardReady, setCreativeStoryboardReady] = useState(false)
  const [showCreate, setShowCreate] = useState(false)
  const [showLyricsEditor, setShowLyricsEditor] = useState(false)
  const [showSubtitleEditor, setShowSubtitleEditor] = useState(false)
  const [toast, setToast] = useState('')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [activeView, setActiveView] = useState<'workspace' | 'assets' | 'monitor' | 'storage' | 'gpu-sharing'>('workspace')
  const [newName, setNewName] = useState('')
  const [newTopic, setNewTopic] = useState('')
  const [newAspect, setNewAspect] = useState('16:9')
  const fileInput = useRef<HTMLInputElement>(null)
  const toastTimer = useRef<number | undefined>(undefined)
  const saveTimer = useRef<number | undefined>(undefined)
  const pendingProjectPatch = useRef<Partial<Project>>({})

  const notify = useCallback((message: string) => {
    setToast(message)
    window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(''), 3600)
  }, [])

  const refreshProjects = useCallback(async () => {
    const list = await api<Project[]>('/projects')
    setProjects(list)
    return list
  }, [])

  const refreshProject = useCallback(async (id: string) => {
    const latest = await api<Project>(`/projects/${id}`)
    setProject(latest)
    setProjects((current) => current.map((item) => item.id === id ? { ...item, ...latest } : item))
    setActiveSceneId((current) => current && latest.scenes?.some((scene) => scene.id === current) ? current : latest.scenes?.[0]?.id || '')
    return latest
  }, [])

  useEffect(() => {
    let mounted = true
    const load = async () => {
      try {
        const authentication = await api<AuthStatus>('/auth/status')
        if (!mounted) return
        setAuthEnabled(authentication.auth_required)
        if (authentication.auth_required && !authentication.authenticated) {
          setAuthRequired(true)
          return
        }
        const [list, status, localModels, overview] = await Promise.all([api<Project[]>('/projects'), api<Health>('/health'), api<{ models: string[] }>('/models'), api<HubOverview>('/hub/overview')])
        if (!mounted) return
        setProjects(list)
        setHealth(status)
        setModels(localModels.models)
        setHubOverview(overview)
        if (localModels.models.length) setModel(localModels.models[0])
      } catch (error) {
        if (!mounted) return
        if ((error as Error).message.includes('access token')) setAuthRequired(true)
        else notify((error as Error).message)
      } finally {
        if (mounted) setLoading(false)
      }
    }
    void load()
    return () => { mounted = false }
  }, [notify])

  useEffect(() => {
    if (activeView !== 'storage' || storageReport) return
    let current = true
    api<StorageReport>('/storage/analysis')
      .then((result) => { if (current) setStorageReport(result) })
      .catch((error: Error) => { if (current) notify(error.message) })
    return () => { current = false }
  }, [activeView, storageReport, notify])

  useEffect(() => {
    if (!project?.id || !project.jobs?.some((job) => job.status === 'queued' || job.status === 'running')) return
    const timer = window.setTimeout(() => {
      Promise.all([refreshProject(project.id), api<HubOverview>('/hub/overview').then(setHubOverview)]).catch((error: Error) => notify(error.message))
    }, 1200)
    return () => window.clearTimeout(timer)
  }, [project, notify, refreshProject])

  useEffect(() => {
    if (activeView !== 'assets') return
    let current = true
    setLibraryLoading(true)
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams({ q: libraryQuery })
      if (libraryType) params.set('media_type', libraryType)
      if (libraryProjectId) params.set('project_id', libraryProjectId)
      api<Array<Asset & { project_name: string }>>(`/hub/assets?${params.toString()}`)
        .then((items) => { if (current) setLibraryAssets(items) })
        .catch((error: Error) => { if (current) notify(error.message) })
        .finally(() => { if (current) setLibraryLoading(false) })
    }, 180)
    return () => { current = false; window.clearTimeout(timer) }
  }, [activeView, libraryQuery, libraryType, libraryProjectId, notify])

  const openProject = async (id: string) => {
    setLoading(true)
    setActiveView('workspace')
    setSidebarOpen(false)
    try {
      const [loadedProject, scriptList, notes, versions] = await Promise.all([
        refreshProject(id),
        api<CreativeScriptsResponse>(`/projects/${id}/idea/scripts`),
        api<ReviewNote[]>(`/projects/${id}/reviews`),
        api<DeliverableRecord[]>(`/projects/${id}/deliverables`),
      ])
      const latestScript = scriptList.scripts[0]
      setCreativeProjectId(id)
      setCreativeRecord(latestScript || null)
      setCreativeScriptJson(latestScript ? JSON.stringify(latestScript.script, null, 2) : '')
      setCreativeStoryboardReady(false)
      setReviewNotes(notes)
      setDeliverables(versions)
      setReviewDraft('')
      setReviewSceneId('')
      setReviewDeliverableId('')
      setReviewAssetId('')
      setSelectedReviewAssetId('')
      const versionedVideos = versions.filter((item) => item.output_asset_ids.some((assetId) => loadedProject.assets?.some((asset) => asset.id === assetId && asset.media_type === 'video')))
      setCompareLeftId(versionedVideos[1]?.id || '')
      setCompareRightId(versionedVideos[0]?.id || '')
    } catch (error) {
      notify((error as Error).message)
    } finally {
      setLoading(false)
    }
  }

  const openHubView = (view: 'workspace' | 'assets' | 'monitor' | 'storage' | 'gpu-sharing') => {
    setActiveView(view)
    setProject(null)
    setSidebarOpen(false)
  }

  const refreshStorage = async () => {
    try {
      const result = await api<StorageReport>('/storage/analysis')
      setStorageReport(result)
      setStorageSelection([])
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const referenceLibraryAsset = async (assetId: string) => {
    if (!libraryTargetProjectId) return
    try {
      const result = await api<{ created: boolean }>(`/projects/${libraryTargetProjectId}/asset-references/${assetId}`, { method: 'POST' })
      notify(result.created ? 'Reusable file linked to the selected project without copying it' : 'This file is already linked to the selected project')
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const unlinkProjectAsset = async (assetId: string) => {
    if (!project) return
    try {
      await api(`/projects/${project.id}/asset-references/${assetId}`, { method: 'DELETE' })
      await refreshProject(project.id)
      notify('Shared file unlinked from this project')
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const createProject = async (event: FormEvent) => {
    event.preventDefault()
    try {
      const created = await api<Project>('/projects', json({ name: newName || newTopic.slice(0, 42) || 'Untitled project', topic: newTopic, aspect_ratio: newAspect }))
      setActiveView('workspace')
      setProject(created)
      setCreativeProjectId(created.id)
      setCreativeRecord(null)
      setCreativeScriptJson('')
      setCreativeStoryboardReady(false)
      setReviewNotes([])
      setReviewDraft('')
      setReviewSceneId('')
      setReviewDeliverableId('')
      setReviewAssetId('')
      setDeliverables([])
      setSelectedReviewAssetId('')
      setProjects((current) => [created, ...current])
      setHubOverview((current) => current ? { ...current, project_count: current.project_count + 1, recent_projects: [created, ...current.recent_projects].slice(0, 12) } : current)
      setActiveSceneId('')
      setShowCreate(false)
      setNewName('')
      setNewTopic('')
      notify('Project created')
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const patchProject = (patch: Partial<Project>) => {
    if (!project) return
    setProject((current) => current ? { ...current, ...patch } : current)
    setProjects((current) => current.map((item) => item.id === project.id ? { ...item, ...patch } : item))
    pendingProjectPatch.current = { ...pendingProjectPatch.current, ...patch }
    setSaving(true)
    window.clearTimeout(saveTimer.current)
    const projectId = project.id
    saveTimer.current = window.setTimeout(async () => {
      const body = pendingProjectPatch.current
      pendingProjectPatch.current = {}
      try {
        const saved = await api<Project>(`/projects/${projectId}`, patchJson(body))
        setProject((current) => current?.id === projectId ? { ...current, ...saved } : current)
      } catch (error) {
        notify((error as Error).message)
      } finally {
        setSaving(false)
      }
    }, 500)
  }

  const saveScene = async (scene: Scene) => {
    try {
      await api<Scene>(`/scenes/${scene.id}`, patchJson({ title: scene.title, narration: scene.narration, duration: Number(scene.duration), asset_id: scene.asset_id }))
      setSaving(false)
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const updateSceneLocal = (sceneId: string, patch: Partial<Scene>) => {
    setProject((current) => current ? { ...current, scenes: current.scenes?.map((scene) => scene.id === sceneId ? { ...scene, ...patch } : scene) } : current)
  }

  const addScene = async () => {
    if (!project) return
    try {
      const scene = await api<Scene>(`/projects/${project.id}/scenes`, json({ title: `Scene ${(project.scenes?.length || 0) + 1}`, duration: 4, sort_order: project.scenes?.length || 0 }))
      setProject((current) => current ? { ...current, scenes: [...(current.scenes || []), scene] } : current)
      setActiveSceneId(scene.id)
      setReviewSceneId(scene.id)
      setReviewAssetId('')
      setSelectedReviewAssetId('')
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const removeScene = async (sceneId: string) => {
    try {
      await api(`/scenes/${sceneId}`, { method: 'DELETE' })
      setProject((current) => current ? { ...current, scenes: current.scenes?.filter((scene) => scene.id !== sceneId).map((scene, index) => ({ ...scene, sort_order: index })) } : current)
      setActiveSceneId((current) => current === sceneId ? '' : current)
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const moveScene = async (index: number, direction: -1 | 1) => {
    if (!project?.scenes) return
    const next = [...project.scenes]
    const target = index + direction
    if (target < 0 || target >= next.length) return
    ;[next[index], next[target]] = [next[target], next[index]]
    const reordered = next.map((scene, order) => ({ ...scene, sort_order: order }))
    setProject({ ...project, scenes: reordered })
    try {
      await api(`/projects/${project.id}/scenes/reorder`, json({ scene_ids: reordered.map((scene) => scene.id) }))
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const uploadFiles = async (event: ChangeEvent<HTMLInputElement>) => {
    if (!project || !event.target.files?.length) return
    const files = Array.from(event.target.files)
    setUploading(true)
    try {
      const uploaded: Asset[] = []
      for (const file of files) {
        const body = new FormData()
        body.append('file', file)
        uploaded.push(await api<Asset>(`/projects/${project.id}/assets`, { method: 'POST', body }))
      }
      await refreshProject(project.id)
      const sources = uploaded.filter((asset) => asset.media_type === 'source').map((asset) => asset.id)
      const outputs = uploaded.filter((asset) => asset.media_type === 'image' || asset.media_type === 'video').map((asset) => asset.id)
      const audio = uploaded.filter((asset) => asset.media_type === 'audio').map((asset) => asset.id)
      if (uploaded.length) {
        const version = await api<DeliverableRecord>(`/projects/${project.id}/deliverables`, json({
          format: 'rayvidz-deliverable', schema_version: '1.0', agent: 'Manual upload', tool: 'RAYVIDZ UI',
          status: outputs.length ? 'ready_for_review' : 'draft',
          description: `Imported ${files.map((file) => file.name).join(', ')}`.slice(0, 3000),
          source_asset_ids: sources, output_asset_ids: outputs, audio_asset_ids: audio,
        }))
        setDeliverables((current) => [version, ...current])
        setHubOverview((current) => current ? { ...current, pending_review_count: current.pending_review_count + (version.status === 'ready_for_review' ? 1 : 0), recent_deliverables: [version, ...current.recent_deliverables].slice(0, 12) } : current)
      }
      const preview = uploaded.find((asset) => asset.media_type === 'video' || asset.media_type === 'image')
      if (preview) { setSelectedReviewAssetId(preview.id); setReviewAssetId(preview.id) }
      notify(`${files.length} project file${files.length === 1 ? '' : 's'} added`)
    } catch (error) {
      notify((error as Error).message)
    } finally {
      setUploading(false)
      event.target.value = ''
    }
  }

  const addReviewNote = async () => {
    if (!project || !reviewDraft.trim()) return
    try {
      const note = await api<ReviewNote>(`/projects/${project.id}/reviews`, json({ scene_id: reviewSceneId || null, deliverable_id: reviewDeliverableId || null, asset_id: reviewAssetId || null, text: reviewDraft.trim() }))
      setReviewNotes((current) => [note, ...current].slice(0, 200))
      setReviewDraft('')
      notify('Feedback saved to the project review history')
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const saveDeliverableStatus = async (version: DeliverableRecord, status: DeliverableStatus) => {
    if (!project) return
    try {
      const updated = await api<DeliverableRecord>(`/projects/${project.id}/deliverables/${version.id}`, patchJson({ status }))
      setDeliverables((current) => current.map((item) => item.id === updated.id ? updated : item))
      setHubOverview((current) => {
        if (!current) return current
        const wasPending = version.status === 'ready_for_review'
        const isPending = updated.status === 'ready_for_review'
        return { ...current, pending_review_count: Math.max(0, current.pending_review_count + Number(isPending) - Number(wasPending)), recent_deliverables: current.recent_deliverables.map((item) => item.id === updated.id ? updated : item) }
      })
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const generateStoryboard = async () => {
    if (!project) return
    if (!project.topic.trim()) {
      notify('Add a topic to get the storyboard started')
      return
    }
    if (project.scenes?.length && !window.confirm('Replace the current scenes with a new local AI storyboard?')) return
    setGenerating(true)
    try {
      await api(`/projects/${project.id}/generate-storyboard`, json({ model: model || undefined, scene_count: 5 }))
      await refreshProject(project.id)
      notify(`Storyboard drafted${model ? ` with ${model}` : ''}`)
    } catch (error) {
      notify((error as Error).message)
    } finally {
      setGenerating(false)
    }
  }

  const generateCreativeScript = async () => {
    if (!project?.topic.trim()) {
      notify('Add a video idea first')
      return
    }
    setCreativeBusy('generate')
    try {
      const result = await api<CreativeScriptResponse>(`/projects/${project.id}/idea/scripts`, json({
        brief: {
          idea: project.topic,
          genre: 'comedy',
          duration_seconds: creativeDurationMode === 'manual' ? Math.min(600, Math.max(5, creativeDurationSeconds || 5)) : 10,
          auto_duration: creativeDurationMode === 'auto',
          fps: 30,
          visual_style: 'Colorful blocky 3D animation',
          target_audience: 'general audience',
          tone: 'playful and surprising',
          dialogue_preference: 'optional',
          caption_style: 'meme',
          include_sound_effects: true,
          include_music: false,
          model: model || undefined,
        },
      }))
      setCreativeProjectId(project.id)
      setCreativeRecord(result.script_record)
      setCreativeScriptJson(JSON.stringify(result.script_record.script, null, 2))
      setCreativeStoryboardReady(false)
      notify(`Structured script drafted${result.script_record.model ? ` with ${result.script_record.model}` : ''}`)
    } catch (error) {
      notify((error as Error).message)
    } finally {
      setCreativeBusy('')
    }
  }

  const reviseCreativeScript = async () => {
    if (!project || !creativeRecord || !creativeRevision.trim()) return
    let edited: Record<string, unknown>
    try {
      edited = JSON.parse(creativeScriptJson) as Record<string, unknown>
    } catch {
      notify('The script editor must contain valid JSON before revision')
      return
    }
    setCreativeBusy('revise')
    try {
      const result = await api<CreativeScriptResponse>(`/projects/${project.id}/idea/scripts/${creativeRecord.id}/revise`, json({ instructions: creativeRevision, script: edited, mode: 'ai' }))
      setCreativeRecord(result.script_record)
      setCreativeScriptJson(JSON.stringify(result.script_record.script, null, 2))
      setCreativeRevision('')
      setCreativeStoryboardReady(false)
      notify('A new script version is ready to review')
    } catch (error) {
      notify((error as Error).message)
    } finally {
      setCreativeBusy('')
    }
  }

  const approveCreativeScript = async () => {
    if (!project || !creativeRecord) return
    let script: Record<string, unknown>
    try {
      script = JSON.parse(creativeScriptJson) as Record<string, unknown>
    } catch {
      notify('The script editor must contain valid JSON before approval')
      return
    }
    setCreativeBusy('approve')
    try {
      const result = await api<CreativeScriptResponse>(`/projects/${project.id}/idea/scripts/${creativeRecord.id}/approve`, json({ script }))
      setCreativeRecord(result.script_record)
      setCreativeScriptJson(JSON.stringify(result.script_record.script, null, 2))
      setCreativeStoryboardReady(false)
      notify('Script approved and saved to this project')
    } catch (error) {
      notify((error as Error).message)
    } finally {
      setCreativeBusy('')
    }
  }

  const buildCreativeStoryboard = async () => {
    if (!project || !creativeRecord) return
    setCreativeBusy('storyboard')
    try {
      const result = await api<{ frame_count: number; scene_count: number }>(`/projects/${project.id}/idea/scripts/${creativeRecord.id}/storyboard`, { method: 'POST' })
      setCreativeStoryboardReady(true)
      notify(`Storyboard built: ${result.scene_count} scenes, ${result.frame_count} frames`)
    } catch (error) {
      notify((error as Error).message)
    } finally {
      setCreativeBusy('')
    }
  }

  const renderCreativeStoryboard = async (mode: 'preview' | 'final') => {
    if (!project || !creativeRecord) return
    setCreativeBusy(mode === 'preview' ? 'preview' : 'render')
    try {
      const result = await api<Job & { mode: 'preview' | 'final'; rendered_seconds: number; width: number; height: number }>(
        `/projects/${project.id}/idea/scripts/${creativeRecord.id}/storyboard/render`,
        json(mode === 'preview' ? { mode, preview_seconds: creativePreviewSeconds } : { mode }),
      )
      await refreshProject(project.id)
      notify(mode === 'preview'
        ? `${result.rendered_seconds.toFixed(1)}s low-resolution preview queued (${result.width}×${result.height})`
        : 'Full-quality 3D render queued')
    } catch (error) {
      notify((error as Error).message)
    } finally {
      setCreativeBusy('')
    }
  }

  const requestExport = async () => {
    if (!project) return
    const scenes = project.scenes || []
    if (!scenes.length) {
      notify('Add scene cards and attach images or clips to assemble them. To review a finished agent render, upload its MP4 to Project files.')
      return
    }
    if (scenes.some((scene) => !scene.asset_id)) {
      notify('Attach an uploaded image or clip to every scene. Blender projects stay available as source deliverables and are rendered directly with Blender.')
      return
    }
    const soundtrack = document.querySelector<HTMLSelectElement>('#soundtrack')?.value || ''
    try {
      await api(`/projects/${project.id}/exports`, json({ audio_asset_id: soundtrack || null }))
      await refreshProject(project.id)
      notify('Export queued — you can keep editing while it renders')
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const requestLyricsExport = async (sourceFile: File | null, sourceAssetId: string | null, backgroundFile: File | null, backgroundAssetId: string | null, cues: LyricsCue[], aspectRatio: string, textPosition: 'lower-third' | 'screen-center', lyricsBox: LyricsBox, fontColor: string, outlineColor: string, audioEnhancement: boolean, bassGainDb: number) => {
    if (!project) return
    try {
      let sourceId = sourceAssetId
      if (sourceFile) {
        const sourceBody = new FormData()
        sourceBody.append('file', sourceFile)
        const source = await api<Asset>(`/projects/${project.id}/assets`, { method: 'POST', body: sourceBody })
        sourceId = source.id
      }
      let savedBackgroundId = backgroundAssetId
      if (backgroundFile) {
        const backgroundBody = new FormData()
        backgroundBody.append('file', backgroundFile)
        const background = await api<Asset>(`/projects/${project.id}/assets`, { method: 'POST', body: backgroundBody })
        savedBackgroundId = background.id
      }
      await api(`/projects/${project.id}/lyrics-exports`, json({ source_asset_id: sourceId, background_asset_id: savedBackgroundId || null, cues, aspect_ratio: aspectRatio, text_position: textPosition, lyrics_box_x: lyricsBox.x, lyrics_box_y: lyricsBox.y, lyrics_box_width: lyricsBox.width, lyrics_box_height: lyricsBox.height, font_color: fontColor, outline_color: outlineColor, audio_enhancement: audioEnhancement, bass_gain_db: bassGainDb }))
      await refreshProject(project.id)
      setShowLyricsEditor(false)
      notify('Lyrics video queued for export')
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const requestLyricsSync = async (sourceFile: File | null, sourceAssetId: string | null, cues: LyricsCue[], signal: AbortSignal, onSourceSaved: (assetId: string) => void, autoCue = false) => {
    if (!project) throw new Error('Open a project before syncing lyric timing.')
    let savedSourceId = sourceAssetId
    if (sourceFile) {
      const sourceBody = new FormData()
      sourceBody.append('file', sourceFile)
      const source = await api<Asset>(`/projects/${project.id}/assets`, { method: 'POST', body: sourceBody, signal })
      savedSourceId = source.id
      await refreshProject(project.id)
      onSourceSaved(source.id)
    }
    if (!savedSourceId) throw new Error('Choose a track before syncing lyric timing.')
    const result = await api<LyricsSyncResult>(`/projects/${project.id}/lyrics-sync`, {
      ...json({ source_asset_id: savedSourceId, cues, auto_cue: autoCue }),
      signal,
    })
    return { ...result, sourceAssetId: savedSourceId }
  }

  const requestLyricsCleanup = async (sourceFile: File | null, sourceAssetId: string | null, selectedModel: string, lyricsText: string, signal: AbortSignal, onSourceSaved: (assetId: string) => void) => {
    if (!project) throw new Error('Open a project before reviewing lyrics.')
    let savedSourceId = sourceAssetId
    if (sourceFile) {
      const sourceBody = new FormData()
      sourceBody.append('file', sourceFile)
      const source = await api<Asset>(`/projects/${project.id}/assets`, { method: 'POST', body: sourceBody, signal })
      savedSourceId = source.id
      await refreshProject(project.id)
      onSourceSaved(source.id)
    }
    if (!savedSourceId) throw new Error('Choose a saved audio or video track before reviewing lyrics.')
    const result = await api<LyricsCleanupResult>(`/projects/${project.id}/lyrics-cleanup`, {
      ...json({ source_asset_id: savedSourceId, model: selectedModel, lyrics_text: lyricsText }),
      signal,
    })
    return { ...result, sourceAssetId: savedSourceId }
  }

  const requestSubtitleTranscription = async (sourceFile: File | null, sourceAssetId: string | null, language: string, signal: AbortSignal, onSourceSaved: (assetId: string) => void) => {
    if (!project) throw new Error('Open a project before creating subtitles.')
    let savedSourceId = sourceAssetId
    if (sourceFile) {
      const sourceBody = new FormData()
      sourceBody.append('file', sourceFile)
      const source = await api<Asset>(`/projects/${project.id}/assets`, { method: 'POST', body: sourceBody, signal })
      savedSourceId = source.id
      await refreshProject(project.id)
      onSourceSaved(source.id)
    }
    if (!savedSourceId) throw new Error('Choose an audio or video track before transcribing.')
    const result = await api<SubtitleTranscriptionResult>(`/projects/${project.id}/subtitles-transcribe`, {
      ...json({ source_asset_id: savedSourceId, language: language || null }),
      signal,
    })
    return { ...result, sourceAssetId: savedSourceId }
  }

  const cancelJob = async (job: Job) => {
    try {
      await api(`/jobs/${job.id}/cancel`, { method: 'POST' })
      if (project) await refreshProject(project.id)
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const deleteProject = async () => {
    if (!project || !window.confirm(`Delete “${project.name}” and its stored media?`)) return
    try {
      await api(`/projects/${project.id}`, { method: 'DELETE' })
      setProject(null)
      await refreshProjects()
      notify('Project deleted')
    } catch (error) {
      notify((error as Error).message)
    }
  }

  const login = async (event: FormEvent) => {
    event.preventDefault()
    setAuthSubmitting(true)
    try {
      await api<void>('/auth/login', json({ token: authToken }))
      const [list, status, localModels] = await Promise.all([api<Project[]>('/projects'), api<Health>('/health'), api<{ models: string[] }>('/models')])
      setProjects(list)
      setHealth(status)
      setModels(localModels.models)
      if (localModels.models.length) setModel(localModels.models[0])
      setAuthRequired(false)
      setAuthEnabled(true)
      setAuthToken('')
      notify('Connected to the private studio')
    } catch (error) {
      notify((error as Error).message)
    } finally {
      setAuthSubmitting(false)
    }
  }

  const logout = async () => {
    try {
      await api<void>('/auth/logout', { method: 'POST' })
    } finally {
      setProject(null)
      setProjects([])
      setAuthRequired(true)
    }
  }

  const projectAssets = project?.assets || []
  const imageAssets = projectAssets.filter((asset) => asset.media_type === 'image' || asset.media_type === 'video')
  const audioAssets = projectAssets.filter((asset) => asset.media_type === 'audio')
  const latestCompleted = useMemo(() => project?.jobs?.find((job) => job.status === 'completed' && ['video_export', 'lyrics_video', 'production_render'].includes(job.kind || '')), [project?.jobs])
  const selectedScene = project?.scenes?.find((scene) => scene.id === activeSceneId)
  const selectedAsset = selectedReviewAssetId
    ? projectAssets.find((asset) => asset.id === selectedReviewAssetId)
    : selectedScene?.asset_id ? projectAssets.find((asset) => asset.id === selectedScene.asset_id) : undefined
  const reviewDeliverable = deliverables.find((item) => item.id === reviewDeliverableId)
  const reviewAssetIds = reviewDeliverable ? [...reviewDeliverable.output_asset_ids, ...reviewDeliverable.source_asset_ids, ...reviewDeliverable.audio_asset_ids] : []
  const reviewAssets = reviewAssetIds.map((id) => projectAssets.find((asset) => asset.id === id)).filter((asset): asset is Asset => Boolean(asset))
  const comparisonOptions = deliverables.filter((item) => item.output_asset_ids.some((id) => projectAssets.some((asset) => asset.id === id && asset.media_type === 'video')))
  const compareVideoAsset = (deliverableId: string) => {
    const version = deliverables.find((item) => item.id === deliverableId)
    const assetId = version?.output_asset_ids.find((id) => projectAssets.some((asset) => asset.id === id && asset.media_type === 'video'))
    return projectAssets.find((asset) => asset.id === assetId)
  }
  const compareLeftAsset = compareVideoAsset(compareLeftId)
  const compareRightAsset = compareVideoAsset(compareRightId)
  const selectedCleanupBytes = storageReport?.cleanup_candidates.filter((group) => storageSelection.includes(group.job_id)).reduce((sum, group) => sum + group.bytes, 0) || 0

  if (authRequired) return <AuthGate value={authToken} busy={authSubmitting} onChange={setAuthToken} onSubmit={login} />

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}>
        <div className="brand-row">
          <div className="brand-mark"><span>R</span></div>
          <div><div className="brand-name">RAYVIDZ</div><div className="brand-caption">LOCAL VIDEO STUDIO</div></div>
          <button className="icon-button sidebar-close" onClick={() => setSidebarOpen(false)} aria-label="Close menu"><Icon name="close" /></button>
        </div>
        <button className={`nav-link ${activeView === 'workspace' && !project ? 'nav-active' : ''}`} onClick={() => openHubView('workspace')}><Icon name="grid" /> <span>Dashboard &amp; projects</span></button>
        <button className={`nav-link ${activeView === 'assets' ? 'nav-active' : ''}`} onClick={() => openHubView('assets')}><Icon name="image" /> <span>Asset library</span></button>
        <button className={`nav-link ${activeView === 'monitor' ? 'nav-active' : ''}`} onClick={() => openHubView('monitor')}><Icon name="clock" /> <span>Production monitor</span></button>
        <button className={`nav-link ${activeView === 'storage' ? 'nav-active' : ''}`} onClick={() => openHubView('storage')}><Icon name="download" /> <span>Storage &amp; exports</span></button>
        <button className={`nav-link ${activeView === 'gpu-sharing' ? 'nav-active' : ''}`} onClick={() => openHubView('gpu-sharing')}><Icon name="layers" /> <span>GPU sharing</span></button>
        <div className="side-section-label"><span>YOUR WORK</span><button className="tiny-icon" onClick={() => setShowCreate(true)} aria-label="Create project"><Icon name="plus" size={16} /></button></div>
        <div className="project-nav-list">
          {projects.map((item) => <button key={item.id} className={`project-nav-item ${project?.id === item.id ? 'project-nav-active' : ''}`} onClick={() => openProject(item.id)}>
            <span className="project-nav-dot" /> <span className="project-nav-text">{item.name || 'Untitled project'}</span>
          </button>)}
          {!projects.length && <p className="sidebar-empty">Your projects will show up here.</p>}
        </div>
        <div className="sidebar-foot">
          <div className="local-status"><span className={`status-dot ${health?.ok ? '' : 'status-off'}`} /><span>{health?.ok ? 'Private studio online' : 'Starting studio'}</span></div>
          <div className="sidebar-footnote">Your files stay on this computer.</div>
        </div>
      </aside>
      {sidebarOpen && <button className="mobile-shade" aria-label="Close menu" onClick={() => setSidebarOpen(false)} />}

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button className="icon-button menu-button" onClick={() => setSidebarOpen(true)} aria-label="Open menu"><Icon name="menu" /></button>
            {project ? <><button className="crumb-back" onClick={() => openHubView('workspace')}><Icon name="back" size={16} /> Projects</button><span className="crumb-slash">/</span><span className="crumb-current">{project.name}</span></> : <span className="topbar-view">{activeView === 'gpu-sharing' ? 'GPU sharing' : activeView === 'assets' ? 'Asset library' : activeView === 'monitor' ? 'Production monitor' : activeView === 'storage' ? 'Storage & exports' : 'Dashboard'}</span>}
          </div>
          <div className="topbar-right">
            <span className="local-pill"><span className="status-dot" /> LOCAL ONLY</span>
            {authEnabled && <button className="lock-session" onClick={logout}>Lock session</button>}
            <div className="avatar">RV</div>
          </div>
        </header>

        {activeView === 'gpu-sharing' ? <GpuSharingPanel onNotify={notify} /> : activeView === 'assets' ? <AssetLibraryView assets={libraryAssets} projects={projects} query={libraryQuery} mediaType={libraryType} projectId={libraryProjectId} targetProjectId={libraryTargetProjectId} loading={libraryLoading} onQuery={setLibraryQuery} onMediaType={setLibraryType} onProjectId={setLibraryProjectId} onTargetProjectId={setLibraryTargetProjectId} onReferenceAsset={referenceLibraryAsset} onOpenProject={openProject} /> : activeView === 'monitor' ? <ProductionMonitorView overview={hubOverview} onOpenProject={openProject} /> : activeView === 'storage' ? <StorageExportsView report={storageReport} jobs={hubOverview?.recent_exports || []} selected={storageSelection} selectedBytes={selectedCleanupBytes} onToggle={(jobId) => setStorageSelection((current) => current.includes(jobId) ? current.filter((item) => item !== jobId) : [...current, jobId])} onRefresh={refreshStorage} onOpenProject={openProject} /> : loading && !project && !projects.length ? <div className="loading-screen"><div className="loader" /><span>Warming up your studio</span></div> : project ? (
          <section className="studio-view">
            <div className="studio-heading">
              <div>
                <div className="eyebrow"><span className="eyebrow-line" /> PRODUCTION PROJECT</div>
                <div className="title-edit-row">
                  <input aria-label="Project name" className="studio-title-input" value={project.name} onChange={(event) => patchProject({ name: event.target.value })} />
                  <span className={`save-state ${saving ? 'saving' : ''}`}><Icon name={saving ? 'clock' : 'check'} size={13} /> {saving ? 'Saving' : 'Saved'}</span>
                </div>
              </div>
              <div className="heading-actions">
                <button className="text-button danger-text" onClick={deleteProject}><Icon name="trash" size={15} /> Delete project</button>
                <button className="small-secondary lyrics-launch" onClick={() => setShowLyricsEditor(true)}><Icon name="audio" size={15} /> Lyrics video</button>
                <button className="small-secondary subtitle-launch" onClick={() => setShowSubtitleEditor(true)}>Subtitles</button>
                <button className="primary-button export-button" onClick={requestExport} disabled={project.jobs?.some((job) => job.status === 'queued' || job.status === 'running')}><Icon name="play" size={16} /> Assemble media</button>
              </div>
            </div>
            <div className="studio-meta-row">
              <div className="meta-chip"><Icon name="clock" size={14} /> Updated {formatDate(project.updated_at)}</div>
              <span className="meta-divider" />
              <div className="meta-chip"><Icon name="layers" size={14} /> {project.scenes?.length || 0} scenes</div>
              <span className="meta-divider" />
              <div className="meta-chip"><Icon name="image" size={14} /> {projectAssets.length} project files</div>
            </div>

            <div className="workbench-grid">
              <div className="workbench-main">
                <section className="panel production-brief-panel">
                  <div className="panel-heading">
                    <div className="panel-heading-left"><div className="section-icon accent-icon"><Icon name="film" /></div><div><h2>Agent production</h2><p>Codex or Claude creates scenes with Blender; RAYVIDZ keeps the work reviewable.</p></div></div>
                    <span className="local-tag"><span className="status-dot" /> PROJECT HUB</span>
                  </div>
                  <label className="field-label" htmlFor="topic">PROJECT BRIEF</label>
                  <textarea id="topic" className="topic-input" placeholder="Describe the production, visual goals, and delivery requirements…" value={project.topic} onChange={(event) => patchProject({ topic: event.target.value })} />
                  <label className="field-label" htmlFor="agent-production-notes">SCRIPT AND PRODUCTION NOTES</label>
                  <textarea id="agent-production-notes" className="topic-input production-notes-input" placeholder="Paste approved narration, shot notes, or production instructions for your agent…" value={project.script} onChange={(event) => patchProject({ script: event.target.value })} />
                  <div className="agent-handoff">
                    <span className="handoff-step"><b>01</b> Agent authors the scene and animation in Blender</span>
                    <span className="handoff-step"><b>02</b> Upload the .blend, source script, previews, and MP4</span>
                    <span className="handoff-step"><b>03</b> Review versions here and leave scene-specific feedback</span>
                  </div>
                  <button className="secondary-button ai-button" onClick={() => fileInput.current?.click()} disabled={uploading}><Icon name="upload" size={15} /> {uploading ? 'Uploading files…' : 'Add agent deliverables'}</button>
                </section>

                <details className="panel legacy-tools">
                  <summary>Legacy idea-to-video tools <span>For projects using the older storyboard compiler</span></summary>
                  <section className="idea-panel">
                  <div className="panel-heading">
                    <div className="panel-heading-left"><div className="section-icon accent-icon"><Icon name="spark" /></div><div><h2>Start with a story</h2><p>Your idea becomes the spine of the whole video.</p></div></div>
                    <span className="local-tag"><span className="status-dot" /> ON DEVICE</span>
                  </div>
                  <label className="field-label" htmlFor="legacy-topic">VIDEO TOPIC OR BRIEF</label>
                  <textarea id="legacy-topic" className="topic-input" placeholder="A quiet weekend exploring the hidden gardens of Singapore…" value={project.topic} onChange={(event) => patchProject({ topic: event.target.value })} />
                  <div className="creative-duration-row">
                    <label className="field-label" htmlFor="creative-duration-mode">SCRIPT LENGTH</label>
                    <div className="creative-duration-controls">
                      <select id="creative-duration-mode" aria-label="Script duration mode" value={creativeDurationMode} onChange={(event) => setCreativeDurationMode(event.target.value as 'auto' | 'manual')}>
                        <option value="auto">Fit to script</option>
                        <option value="manual">Set target</option>
                      </select>
                      {creativeDurationMode === 'manual' && <label className="creative-duration-input"><input aria-label="Target duration in seconds" type="number" min="5" max="600" step="1" value={creativeDurationSeconds} onChange={(event) => setCreativeDurationSeconds(Number(event.target.value))} /> sec</label>}
                    </div>
                    <p className="creative-duration-note">{creativeDurationMode === 'auto' ? 'Runtime follows the generated narration, dialogue, and scene beats.' : 'The generated script will be timed to this length.'}</p>
                  </div>
                  <div className="idea-actions">
                    <div className="model-picker-wrap">
                      <span className={`model-status ${models.length ? '' : 'model-status-off'}`} />
                      <select aria-label="Local AI model" value={model} onChange={(event) => setModel(event.target.value)} disabled={!models.length}>
                        {models.length ? models.map((item) => <option key={item} value={item}>{item}</option>) : <option value="">No local model found</option>}
                      </select>
                    </div>
                    <button className="secondary-button ai-button" onClick={generateCreativeScript} disabled={Boolean(creativeBusy) || !project.topic.trim()}><Icon name="wand" size={16} /> {creativeBusy === 'generate' ? 'Writing script…' : 'Generate structured script'} <span className="offline-chip">IDEA TO VIDEO</span></button>
                    <button className="small-secondary" onClick={generateStoryboard} disabled={generating || !models.length || !project.topic.trim()}>{generating ? 'Drafting…' : 'Legacy storyboard'}</button>
                  </div>
                  {!models.length && <div className="inline-hint">Without a local model, RayVidz uses its built-in structured draft template. Start Ollama for Qwen writing and AI-assisted revisions.</div>}
                  {creativeRecord && creativeProjectId === project.id ? <div className="script-wrap">
                    <div className="script-head"><span>STRUCTURED SCRIPT · V{creativeRecord.version}</span><span className="script-runtime">{creativeRecord.brief.auto_duration ? 'FIT TO SCRIPT · ' : 'TARGET · '}{((Number(creativeRecord.script.duration_frames) || 0) / (Number(creativeRecord.script.fps) || creativeRecord.brief.fps || 30)).toFixed(1)}s · {Number(creativeRecord.script.duration_frames) || 0} FRAMES</span><span className="local-tag compact-tag">{creativeRecord.status.toUpperCase()}</span></div>
                    <textarea className="script-textarea creative-json-editor" aria-label="Structured script JSON" spellCheck={false} value={creativeScriptJson} onChange={(event) => { setCreativeScriptJson(event.target.value); setCreativeStoryboardReady(false) }} />
                    <label className="field-label creative-revision-label" htmlFor="creative-revision">REVISION NOTES</label>
                    <textarea id="creative-revision" className="creative-revision-input" placeholder="For example: make the reveal more surprising and keep the third door for the final beat." value={creativeRevision} onChange={(event) => setCreativeRevision(event.target.value)} />
                    <div className="creative-action-row">
                      <button className="small-secondary" onClick={reviseCreativeScript} disabled={Boolean(creativeBusy) || !creativeRevision.trim()}>{creativeBusy === 'revise' ? 'Revising…' : 'Revise with Qwen'}</button>
                      <button className="small-secondary" onClick={approveCreativeScript} disabled={Boolean(creativeBusy)}>{creativeBusy === 'approve' ? 'Saving…' : 'Approve / save'}</button>
                      <button className="small-secondary" onClick={buildCreativeStoryboard} disabled={Boolean(creativeBusy) || creativeRecord.status !== 'approved'}>{creativeBusy === 'storyboard' ? 'Building…' : 'Build storyboard'}</button>
                      <label className="preview-duration-control">Preview length
                        <select aria-label="Preview duration in seconds" value={creativePreviewSeconds} onChange={(event) => setCreativePreviewSeconds(Number(event.target.value))}>
                          {[1, 2, 3].map((seconds) => <option key={seconds} value={seconds}>{seconds}s</option>)}
                        </select>
                      </label>
                      <button className="small-secondary" onClick={() => renderCreativeStoryboard('preview')} disabled={Boolean(creativeBusy) || !creativeStoryboardReady}>{creativeBusy === 'preview' ? 'Queueing preview…' : `Preview ${creativePreviewSeconds}s`}</button>
                      <button className="secondary-button" onClick={() => renderCreativeStoryboard('final')} disabled={Boolean(creativeBusy) || !creativeStoryboardReady}>{creativeBusy === 'render' ? 'Queueing…' : 'Render 3D video'}</button>
                    </div>
                    <div className="inline-hint">Preview renders the first 1–3 seconds at a maximum of 480×270. Full render uses the project’s output settings.</div>
                  </div> : project.script && <div className="script-wrap"><div className="script-head"><span>WORKING SCRIPT</span><span className="local-tag compact-tag">EDITABLE</span></div><textarea className="script-textarea" aria-label="Script" value={project.script} onChange={(event) => patchProject({ script: event.target.value })} /></div>}
                  </section>
                </details>

                <section className="panel storyboard-panel">
                  <div className="panel-heading storyboard-head">
                    <div className="panel-heading-left"><div className="section-icon"><Icon name="layers" /></div><div><h2>Scene review</h2><p>Inspect a beat, attach its preview, and leave focused notes.</p></div></div>
                    <button className="small-secondary" onClick={addScene}><Icon name="plus" size={15} /> Add scene</button>
                  </div>
                  {project.scenes?.length ? <div className="scene-list">
                    {project.scenes.map((scene, index) => <SceneCard key={scene.id} scene={scene} index={index} total={project.scenes?.length || 0} assets={imageAssets} selected={activeSceneId === scene.id} onSelect={() => { setActiveSceneId(scene.id); setReviewSceneId(scene.id); setSelectedReviewAssetId('') }} onChange={(patch) => updateSceneLocal(scene.id, patch)} onSave={(next) => saveScene(next)} onMove={(direction) => moveScene(index, direction)} onRemove={() => removeScene(scene.id)} />)}
                  </div> : <div className="empty-scenes"><div className="empty-scene-art"><div className="empty-frame"><Icon name="film" size={27} /></div><span className="art-spark art-spark-a" /><span className="art-spark art-spark-b" /></div><h3>Bring in the first scene</h3><p>Upload scene stills or clips from your agent, then add a scene card to review its visual, timing, and narration.</p><button className="secondary-button ai-button" onClick={() => fileInput.current?.click()}><Icon name="upload" size={15} /> Upload scene previews</button><button className="small-secondary" onClick={addScene}><Icon name="plus" size={15} /> Add a scene to review</button></div>}
                  {Boolean(project.scenes?.length) && <div className="storyboard-footer"><span>{project.scenes?.length} scene{project.scenes?.length === 1 ? '' : 's'} <span className="footer-dot">·</span> {Math.round((project.scenes || []).reduce((sum, scene) => sum + Number(scene.duration || 0), 0))} sec total</span><span>Drag with arrows to reorder</span></div>}
                </section>

                <section className="panel versions-panel">
                  <div className="panel-heading"><div className="panel-heading-left"><div className="section-icon"><Icon name="layers" /></div><div><h2>Production versions</h2><p>Versioned source, preview, audio, and rendered output files.</p></div></div><span className="queue-count">{deliverables.length.toString().padStart(2, '0')}</span></div>
                  {deliverables.length ? <div className="version-list">{deliverables.map((version) => {
                    const linkedIds = [...version.output_asset_ids, ...version.source_asset_ids, ...version.audio_asset_ids]
                    const linkedFiles = linkedIds.map((id) => projectAssets.find((asset) => asset.id === id)).filter((asset): asset is Asset => Boolean(asset))
                    const sceneTitle = project.scenes?.find((scene) => scene.id === version.scene_id)?.title
                    return <article className="version-card" key={version.id}>
                      <div className="version-card-head"><div><b>V{version.version.toString().padStart(2, '0')} · {version.agent}</b><small>{version.tool} · {formatDate(version.created_at)}{sceneTitle ? ` · ${sceneTitle}` : ''}</small></div><select aria-label={`Status for version ${version.version}`} value={version.status} onChange={(event) => void saveDeliverableStatus(version, event.target.value as DeliverableStatus)}><option value="draft">Draft</option><option value="ready_for_review">Ready for Review</option><option value="revision_requested">Revision Requested</option><option value="approved">Approved</option></select></div>
                      {version.description && <p className="version-description">{version.description}</p>}
                      <div className="version-files">{linkedFiles.map((asset) => <div className="version-file" key={asset.id}><button onClick={() => { if (asset.media_type === 'image' || asset.media_type === 'video') { setSelectedReviewAssetId(asset.id); setReviewAssetId(asset.id); setReviewDeliverableId(version.id); if (version.scene_id) { setActiveSceneId(version.scene_id); setReviewSceneId(version.scene_id) } } }} disabled={asset.media_type === 'audio' || asset.media_type === 'source'}><span>{asset.media_type.toUpperCase()}</span>{asset.original_name}</button><a href={asset.url} download={asset.original_name} aria-label={`Download ${asset.original_name}`}><Icon name="download" size={13} /></a></div>)}</div>
                    </article>
                  })}</div> : <div className="asset-empty-note">Uploads are registered as a version automatically. Agents can also import a V1 deliverable through the project API.</div>}
                  {comparisonOptions.length > 1 && <details className="version-comparison"><summary>Compare rendered versions side by side</summary><div className="compare-controls"><label>Version A<select value={compareLeftId} onChange={(event) => setCompareLeftId(event.target.value)}>{comparisonOptions.map((item) => <option key={item.id} value={item.id}>V{item.version} · {item.agent}</option>)}</select></label><label>Version B<select value={compareRightId} onChange={(event) => setCompareRightId(event.target.value)}>{comparisonOptions.map((item) => <option key={item.id} value={item.id}>V{item.version} · {item.agent}</option>)}</select></label></div><div className="compare-players">{compareLeftAsset && <div><small>VERSION A · {compareLeftAsset.original_name}</small><video controls playsInline src={compareLeftAsset.url} /></div>}{compareRightAsset && <div><small>VERSION B · {compareRightAsset.original_name}</small><video controls playsInline src={compareRightAsset.url} /></div>}</div></details>}
                </section>

                <section className="panel review-panel">
                  <div className="panel-heading"><div className="panel-heading-left"><div className="section-icon accent-icon"><Icon name="check" /></div><div><h2>Feedback for your agent</h2><p>Notes stay attached to this project and are visible through the agent API.</p></div></div></div>
                  <label className="field-label" htmlFor="review-scene">FEEDBACK TARGET</label>
                  <select id="review-scene" className="review-scene-select" value={reviewSceneId} onChange={(event) => setReviewSceneId(event.target.value)}><option value="">Whole project</option>{(project.scenes || []).map((scene, index) => <option key={scene.id} value={scene.id}>Scene {index + 1}: {scene.title}</option>)}</select>
                  <label className="field-label" htmlFor="review-version">PRODUCTION VERSION</label>
                  <select id="review-version" className="review-scene-select" value={reviewDeliverableId} onChange={(event) => { const id = event.target.value; const version = deliverables.find((item) => item.id === id); setReviewDeliverableId(id); setReviewSceneId(version?.scene_id || ''); setReviewAssetId(version ? [...version.output_asset_ids, ...version.source_asset_ids, ...version.audio_asset_ids][0] || '' : '') }}><option value="">Project-level feedback</option>{deliverables.map((version) => <option key={version.id} value={version.id}>V{version.version} · {version.agent} · {version.status.replaceAll('_', ' ')}</option>)}</select>
                  {reviewDeliverable && <select className="review-scene-select review-asset-select" aria-label="Feedback file version" value={reviewAssetId} onChange={(event) => setReviewAssetId(event.target.value)}><option value="">Whole version</option>{reviewAssets.map((asset) => <option key={asset.id} value={asset.id}>{asset.original_name}</option>)}</select>}
                  <textarea className="review-input" aria-label="Review feedback" placeholder="Describe the change you want. For example: keep the camera wider so the falling apple stays in frame." value={reviewDraft} onChange={(event) => setReviewDraft(event.target.value)} />
                  <div className="review-submit-row"><span>{reviewNotes.length} saved note{reviewNotes.length === 1 ? '' : 's'}</span><button className="small-secondary" onClick={addReviewNote} disabled={!reviewDraft.trim()}>Save feedback</button></div>
                  {reviewNotes.length ? <div className="review-note-list">{reviewNotes.slice(0, 30).map((note) => { const version = deliverables.find((item) => item.id === note.deliverable_id); const reviewedAsset = projectAssets.find((asset) => asset.id === note.asset_id); return <article className="review-note" key={note.id}><div className="review-note-meta"><b>{note.scene_title}{version ? ` · V${version.version}` : ''}</b><time>{formatDate(note.created_at)}</time></div>{reviewedAsset && <small className="review-note-asset">{reviewedAsset.original_name}</small>}<p>{note.text}</p></article> })}</div> : <div className="asset-empty-note">Your review notes will appear here.</div>}
                </section>
              </div>

              <div className="workbench-side">
                <section className="panel preview-panel">
                  <div className="panel-heading preview-heading"><div><h2>Preview monitor</h2><p>{latestCompleted ? 'Latest rendered version' : 'An early look at your active scene'}</p></div><div className="monitor-label"><span className="monitor-dot" /> {latestCompleted ? 'READY' : 'LIVE'}</div></div>
                  <div className={`preview-screen ratio-${project.aspect_ratio.replace(':', '-')}`}>
                    {selectedReviewAssetId && selectedAsset?.media_type === 'image' ? <img src={selectedAsset.url} alt={selectedAsset.original_name} /> : selectedReviewAssetId && selectedAsset?.media_type === 'video' ? <video controls playsInline src={selectedAsset.url} /> : latestCompleted ? <video key={latestCompleted.id} controls playsInline src={`/api/projects/${project.id}/export-preview`} /> : selectedAsset?.media_type === 'image' ? <img src={selectedAsset.url} alt={selectedScene?.title || 'Selected scene'} /> : selectedAsset?.media_type === 'video' ? <video controls muted playsInline src={selectedAsset.url} /> : <div className="preview-placeholder"><div className="preview-grid" /><div className="preview-placeholder-mark"><Icon name="film" size={25} /></div><span>{selectedScene ? 'Choose a visual for this scene' : 'Upload a scene preview or finished video'}</span></div>}
                    {selectedReviewAssetId && selectedAsset && <span className="preview-overlay-label"><span className="status-dot" /> FILE REVIEW</span>}
                    {!selectedReviewAssetId && latestCompleted && <span className="preview-overlay-label"><span className="status-dot" /> RENDERED PREVIEW</span>}
                    {!selectedReviewAssetId && !latestCompleted && selectedAsset && <span className="preview-overlay-label"><span className="status-dot" /> SCENE {(project.scenes || []).findIndex((scene) => scene.id === selectedScene?.id) + 1 || 1}</span>}
                  </div>
                  <div className="preview-info"><div className="preview-scene-name">{selectedReviewAssetId ? selectedAsset?.original_name : latestCompleted ? latestCompleted.output_name : selectedScene?.title || 'No active scene'}</div><span className="preview-format">{project.aspect_ratio} <span>·</span> H.264 MP4</span></div>
                </section>

                <section className="panel assets-panel">
                  <div className="panel-heading assets-heading"><div className="panel-heading-left"><div className="section-icon"><Icon name="image" /></div><div><h2>Project files &amp; versions</h2><p>Each upload stays available as its own version.</p></div></div><button className="tiny-icon upload-trigger" onClick={() => fileInput.current?.click()} aria-label="Upload project files"><Icon name="upload" size={17} /></button></div>
                  <input ref={fileInput} className="visually-hidden" type="file" multiple accept="image/*,video/*,audio/*,.blend,.blend1,.py,.json,.md,.txt,.zip,.srt,.obj,.fbx,.glb,.gltf,.usd,.usda,.usdc,.stl,.ply,.abc,.dae,.mtl" onChange={uploadFiles} />
                  <button className={`upload-drop ${uploading ? 'uploading' : ''}`} onClick={() => fileInput.current?.click()} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); if (fileInput.current && event.dataTransfer.files.length) { const transfer = new DataTransfer(); Array.from(event.dataTransfer.files).forEach((file) => transfer.items.add(file)); fileInput.current.files = transfer.files; fileInput.current.dispatchEvent(new Event('change', { bubbles: true })) } }}>
                    <span className="upload-icon-wrap"><Icon name="upload" size={17} /></span><span><b>{uploading ? 'Adding your files…' : 'Drop files here or browse'}</b><small>Blender files, 3D models, scripts, previews, MP4s, images, and audio · up to 300 MB</small></span><Icon name="plus" size={16} />
                  </button>
                  {projectAssets.length ? <div className="asset-list">{[...projectAssets].sort((a, b) => (b.created_at || '').localeCompare(a.created_at || '')).map((asset) => <AssetRow key={asset.id} asset={asset} onUnlinkShared={asset.shared ? () => void unlinkProjectAsset(asset.id) : undefined} onPreview={() => {
                    if (asset.media_type === 'audio' || asset.media_type === 'source') return
                    setSelectedReviewAssetId(asset.id)
                    setReviewAssetId(asset.id)
                    const version = deliverables.find((item) => [...item.output_asset_ids, ...item.source_asset_ids, ...item.audio_asset_ids].includes(asset.id))
                    setReviewDeliverableId(version?.id || '')
                    if (version?.scene_id) setReviewSceneId(version.scene_id)
                    const scene = project.scenes?.find((item) => item.asset_id === asset.id)
                    if (scene) setActiveSceneId(scene.id)
                  }} />)}</div> : <div className="asset-empty-note">Upload a .blend project, Blender script, scene preview, or finished MP4 to begin.</div>}
                </section>

                <section className="panel export-panel">
                  <div className="panel-heading export-heading"><div className="panel-heading-left"><div className="section-icon accent-icon"><Icon name="play" /></div><div><h2>Export settings</h2><p>Ready for the final cut.</p></div></div><span className="export-format-badge">MP4</span></div>
                  <div className="settings-row"><label htmlFor="aspect">FORMAT</label><select id="aspect" value={project.aspect_ratio} onChange={(event) => patchProject({ aspect_ratio: event.target.value })}><option value="16:9">Landscape · 16:9</option><option value="9:16">Portrait · 9:16</option><option value="1:1">Square · 1:1</option><option value="4:3">Classic · 4:3</option></select></div>
                  <div className="settings-row"><label htmlFor="transition">TRANSITIONS</label><select id="transition" value={project.transition} onChange={(event) => patchProject({ transition: event.target.value as 'fade' | 'cut' })}><option value="fade">Soft fade</option><option value="cut">Clean cut</option></select></div>
                  <div className="settings-row"><label htmlFor="soundtrack">SOUNDTRACK</label><select id="soundtrack"><option value="">No audio track</option>{audioAssets.map((asset) => <option key={asset.id} value={asset.id}>{asset.original_name}</option>)}</select></div>
                  <div className="inline-hint">This assembles scene cards from uploaded images or clips. Use Blender directly for 3D production; upload its .blend source and rendered MP4 here for review.</div>
                  <label className="toggle-row"><input type="checkbox" checked={project.burn_subtitles} onChange={(event) => patchProject({ burn_subtitles: event.target.checked })} /><span className="toggle-switch" /><span>Burn scene narration as subtitles</span></label>
                  <div className="export-capabilities"><span><Icon name="check" size={13} /> 30 FPS</span><span><Icon name="check" size={13} /> H.264</span><span><Icon name="check" size={13} /> SRT captions</span>{health?.hardware_encoding && <span><Icon name="check" size={13} /> RTX NVENC</span>}</div>
                  {health && !health.ffmpeg && <div className="inline-hint warn-hint">FFmpeg is not available. Export will need its executable path configured.</div>}
                </section>

                <JobsPanel jobs={project.jobs || []} onCancel={cancelJob} />
              </div>
            </div>
            <div className="studio-bottom"><div className="bottom-note"><span className="status-dot" /> All work is stored locally on this device</div><button className="text-button" onClick={refreshProjects}><Icon name="more" size={16} /> Project options</button></div>
          </section>
        ) : (
          <Dashboard projects={projects} overview={hubOverview} storageReport={storageReport} onCreate={() => setShowCreate(true)} onOpen={openProject} onOpenLibrary={() => openHubView('assets')} onOpenMonitor={() => openHubView('monitor')} onOpenStorage={() => openHubView('storage')} />
        )}
      </main>

      {showCreate && <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setShowCreate(false)}><form className="create-modal" onSubmit={createProject}>
        <button type="button" className="modal-close icon-button" onClick={() => setShowCreate(false)} aria-label="Close"><Icon name="close" /></button>
        <div className="eyebrow"><span className="eyebrow-line" /> NEW PRODUCTION PROJECT</div><h2>Start with a production.</h2><p>Set a brief for Codex or Claude, create the scenes in Blender, then bring source files, previews, and video versions here for review.</p>
        <label className="field-label" htmlFor="new-project-name">PROJECT NAME</label><input id="new-project-name" autoFocus className="modal-input" value={newName} onChange={(event) => setNewName(event.target.value)} placeholder="My next short film" />
        <label className="field-label" htmlFor="new-project-topic">PROJECT BRIEF</label><textarea id="new-project-topic" className="modal-textarea" value={newTopic} onChange={(event) => setNewTopic(event.target.value)} placeholder="A cinematic four-second Newton apple-fall scene…" />
        <label className="field-label" htmlFor="new-project-aspect">STARTING FORMAT</label><select id="new-project-aspect" className="modal-input" value={newAspect} onChange={(event) => setNewAspect(event.target.value)}><option value="16:9">Landscape · 16:9</option><option value="9:16">Portrait · 9:16</option><option value="1:1">Square · 1:1</option><option value="4:3">Classic · 4:3</option></select>
        <button className="primary-button modal-submit" type="submit">Create project <Icon name="arrow" size={16} /></button>
        <div className="modal-private"><span className="status-dot" /> Projects and uploads remain on this computer</div>
      </form></div>}
      {showLyricsEditor && project && <LyricsVideoEditor
        projectId={project.id}
        assets={projectAssets}
        model={model}
        models={models}
        initialLyrics={project.name.includes('Lyrics Video Sample') && !project.jobs?.some((job) => job.kind === 'lyrics_video' && job.status === 'completed') ? project.script : ''}
        initialSrtUrl={project.jobs?.find((job) => job.kind === 'lyrics_video' && job.status === 'completed')?.captions_url || ''}
        initialSourceAssetId=""
        initialBackgroundAssetId=""
        onClose={() => setShowLyricsEditor(false)}
        onExport={requestLyricsExport}
        onSync={requestLyricsSync}
        onCleanup={requestLyricsCleanup}
      />}
      {showSubtitleEditor && project && <SubtitleEditor
        projectId={project.id}
        projectName={project.name}
        assets={projectAssets}
        onClose={() => setShowSubtitleEditor(false)}
        onTranscribe={requestSubtitleTranscription}
      />}
      {toast && <div className="toast" role="status"><span className="toast-mark"><Icon name="check" size={15} /></span>{toast}</div>}
    </div>
  )
}

function parseLyricTime(value: string): number {
  const parts = value.replace(',', '.').split(':').map(Number)
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2]
  if (parts.length === 2) return parts[0] * 60 + parts[1]
  return Number(value) || 0
}

function lyricsToCues(text: string, duration: number): LyricsCue[] {
  const blocks = text.replace(/\r/g, '').split(/\n\s*\n/).map((block) => block.trim()).filter(Boolean)
  const srt = blocks.flatMap((block) => {
    const lines = block.split('\n')
    const timeIndex = lines.findIndex((line) => line.includes('-->'))
    if (timeIndex < 0) return []
    const time = lines[timeIndex].match(/(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,.]\d{3})/)
    if (!time) return []
    const words = lines.slice(timeIndex + 1).map((line) => line.trim()).filter(Boolean)
    if (!words.length) return []
    const start = parseLyricTime(time[1])
    const end = parseLyricTime(time[2])
    return [{ line1: words[0], line2: words.slice(1).join(' '), start: Math.max(0, start), end: Math.min(duration, end) }]
  })
  if (srt.length) return srt.filter((cue) => cue.start < duration && cue.end > cue.start).slice(0, 500)

  const lrcLines: Array<{ time: number; text: string }> = []
  for (const line of text.replace(/\r/g, '').split('\n')) {
    const stamps = [...line.matchAll(/\[(\d{1,2}):(\d{2}(?:\.\d+)?)\]/g)]
    const lyric = line.replace(/\[\d{1,2}:\d{2}(?:\.\d+)?\]/g, '').trim()
    for (const stamp of stamps) lrcLines.push({ time: Number(stamp[1]) * 60 + Number(stamp[2]), text: lyric })
  }
  if (lrcLines.length) {
    lrcLines.sort((a, b) => a.time - b.time)
    const groups = []
    for (let i = 0; i < lrcLines.length; i += 2) {
      const next = lrcLines[i + 2]?.time ?? duration
      const start = lrcLines[i].time
      groups.push({ line1: lrcLines[i].text, line2: lrcLines[i + 1]?.text || '', start, end: Math.min(duration, Math.max(start + 0.4, next)) })
    }
    return groups.filter((cue) => cue.start < duration && cue.end > cue.start).slice(0, 500)
  }

  const lines = text.replace(/\r/g, '').split('\n').map((line) => line.trim()).filter(Boolean)
  if (!lines.length || duration <= 0) return []
  const pairs: Array<{ line1: string; line2: string }> = []
  for (let i = 0; i < lines.length; i += 2) pairs.push({ line1: lines[i], line2: lines[i + 1] || '' })
  const weights = pairs.map((cue) => Math.max(1, `${cue.line1} ${cue.line2}`.split(/\s+/).filter(Boolean).length))
  const totalWeight = weights.reduce((sum, weight) => sum + weight, 0)
  let elapsed = 0
  return pairs.slice(0, 500).map((cue, index) => {
    const start = elapsed
    elapsed += duration * weights[index] / totalWeight
    return { ...cue, start: Number(start.toFixed(2)), end: Number((index === pairs.length - 1 ? duration : elapsed).toFixed(2)) }
  })
}

function showLyricTime(seconds: number): string {
  if (!Number.isFinite(seconds)) return '00:00.0'
  const minutes = Math.floor(seconds / 60)
  const remaining = (seconds % 60).toFixed(1).padStart(4, '0')
  return `${String(minutes).padStart(2, '0')}:${remaining}`
}

function LyricsVideoEditor({ projectId, assets, model, models, initialLyrics, initialSrtUrl, initialSourceAssetId, initialBackgroundAssetId, onClose, onExport, onSync, onCleanup }: { projectId: string; assets: Asset[]; model: string; models: string[]; initialLyrics: string; initialSrtUrl: string; initialSourceAssetId: string; initialBackgroundAssetId: string; onClose: () => void; onExport: (source: File | null, sourceAssetId: string | null, background: File | null, backgroundAssetId: string | null, cues: LyricsCue[], aspectRatio: string, textPosition: 'lower-third' | 'screen-center', lyricsBox: LyricsBox, fontColor: string, outlineColor: string, audioEnhancement: boolean, bassGainDb: number) => Promise<void>; onSync: (source: File | null, sourceAssetId: string | null, cues: LyricsCue[], signal: AbortSignal, onSourceSaved: (assetId: string) => void, autoCue?: boolean) => Promise<LyricsSyncResult & { sourceAssetId: string }>; onCleanup: (source: File | null, sourceAssetId: string | null, model: string, lyricsText: string, signal: AbortSignal, onSourceSaved: (assetId: string) => void) => Promise<LyricsCleanupResult & { sourceAssetId: string }> }) {
  const [sourceFile, setSourceFile] = useState<File | null>(null)
  const [sourceAssetId, setSourceAssetId] = useState(initialSourceAssetId)
  const [backgroundFile, setBackgroundFile] = useState<File | null>(null)
  const [backgroundAssetId, setBackgroundAssetId] = useState(initialBackgroundAssetId)
  const [lyricsText, setLyricsText] = useState(initialLyrics)
  const [cues, setCues] = useState<LyricsCue[]>([])
  const [timedText, setTimedText] = useState('')
  const [duration, setDuration] = useState(0)
  const [currentTime, setCurrentTime] = useState(0)
  const [aspectRatio, setAspectRatio] = useState('16:9')
  const [textPosition, setTextPosition] = useState<'lower-third' | 'screen-center'>('screen-center')
  const [lyricsBox, setLyricsBox] = useState<LyricsBox>(DEFAULT_LYRICS_BOX)
  const [fontColor, setFontColor] = useState('#FFFFFF')
  const [outlineColor, setOutlineColor] = useState('#081522')
  const [audioEnhancement, setAudioEnhancement] = useState(false)
  const [bassGainDb, setBassGainDb] = useState(0)
  const [draftLoaded, setDraftLoaded] = useState(false)
  const [draftRestored, setDraftRestored] = useState(false)
  const [sampleTimingLoaded, setSampleTimingLoaded] = useState(false)
  const [draftSaveStatus, setDraftSaveStatus] = useState<'loading' | 'unsaved' | 'saving' | 'saved' | 'error'>('loading')
  const [draftUpdatedAt, setDraftUpdatedAt] = useState('')
  const [busy, setBusy] = useState(false)
  const [sourceUrl, setSourceUrl] = useState('')
  const [backgroundUrl, setBackgroundUrl] = useState('')
  const [problem, setProblem] = useState('')
  const [notice, setNotice] = useState('')
  const [assistantBusy, setAssistantBusy] = useState(false)
  const [assistantSuggestions, setAssistantSuggestions] = useState<{ model: string; cues: LyricsCue[]; warning: string } | null>(null)
  const [cleanupBusy, setCleanupBusy] = useState(false)
  const [cleanupSuggestions, setCleanupSuggestions] = useState<(LyricsCleanupResult & { sourceAssetId: string }) | null>(null)
  const [cleanupText, setCleanupText] = useState('')
  const [syncBusy, setSyncBusy] = useState(false)
  const [syncSuggestions, setSyncSuggestions] = useState<(LyricsSyncResult & { sourceAssetId: string }) | null>(null)
  const sourceInput = useRef<HTMLInputElement>(null)
  const backgroundInput = useRef<HTMLInputElement>(null)
  const lyricInput = useRef<HTMLInputElement>(null)
  const playbackAudioRef = useRef<HTMLAudioElement>(null)
  const playbackVideoRef = useRef<HTMLVideoElement>(null)
  const previewStageRef = useRef<HTMLDivElement>(null)
  const lyricsBoxInteraction = useRef<{ mode: 'move' | 'resize'; pointerId: number; startX: number; startY: number; stageWidth: number; stageHeight: number; box: LyricsBox } | null>(null)
  const timingPrefilled = useRef(false)
  const assistantRevision = useRef(0)
  const assistantAbort = useRef<AbortController | null>(null)
  const cleanupRevision = useRef(0)
  const cleanupAbort = useRef<AbortController | null>(null)
  const cleanupLyricsTextarea = useRef<HTMLTextAreaElement>(null)
  const cleanupSourceSwitch = useRef(false)
  const syncRevision = useRef(0)
  const syncAbort = useRef<AbortController | null>(null)
  const syncSourceSwitch = useRef(false)
  const draftSaveQueue = useRef<Promise<void>>(Promise.resolve())
  const draftSaveRevision = useRef(0)
  const sourceAsset = assets.find((asset) => asset.id === sourceAssetId)
  const backgroundAsset = assets.find((asset) => asset.id === backgroundAssetId)
  const isVideoSource = sourceFile?.type.startsWith('video') || sourceAsset?.media_type === 'video'
  const hasSource = Boolean(sourceFile || sourceAsset)

  const saveLyricsDraft = useCallback(async (manual = false): Promise<boolean> => {
    if (!draftLoaded || !sampleTimingLoaded) return false
    const revision = ++draftSaveRevision.current
    const payload = {
      source_asset_id: sourceAssetId || null,
      background_asset_id: backgroundAssetId || null,
      aspect_ratio: aspectRatio,
      text_position: textPosition,
      lyrics_box_x: lyricsBox.x,
      lyrics_box_y: lyricsBox.y,
      lyrics_box_width: lyricsBox.width,
      lyrics_box_height: lyricsBox.height,
      font_color: fontColor,
      outline_color: outlineColor,
      audio_enhancement: audioEnhancement,
      bass_gain_db: bassGainDb,
      lyrics_text: lyricsText,
      timed_text: timedText,
      duration,
      cues,
    }
    setDraftSaveStatus('saving')
    const request = draftSaveQueue.current.catch(() => undefined).then(() => api<{ saved: boolean; updated_at: string }>(`/projects/${projectId}/lyrics-draft`, { ...json(payload), method: 'PUT' }))
    draftSaveQueue.current = request.then(() => undefined, () => undefined)
    try {
      const result = await request
      if (revision === draftSaveRevision.current) {
        setDraftSaveStatus('saved')
        setDraftUpdatedAt(result.updated_at)
        if (manual) setNotice('Lyrics draft saved to this project.')
      }
      return true
    } catch (error) {
      if (revision === draftSaveRevision.current) {
        setDraftSaveStatus('error')
        if (manual) setProblem(`Could not save the lyrics draft: ${(error as Error).message}`)
      }
      return false
    }
  }, [aspectRatio, audioEnhancement, backgroundAssetId, bassGainDb, cues, draftLoaded, duration, fontColor, lyricsBox, lyricsText, outlineColor, projectId, sampleTimingLoaded, sourceAssetId, textPosition, timedText])

  const closeEditor = useCallback(async () => {
    if (busy || !await saveLyricsDraft(true)) return
    assistantAbort.current?.abort()
    assistantAbort.current = null
    cleanupAbort.current?.abort()
    cleanupAbort.current = null
    syncAbort.current?.abort()
    syncAbort.current = null
    onClose()
  }, [busy, onClose, saveLyricsDraft])

  useEffect(() => {
    let cancelled = false
    let restored = false
    let failed = false
    api<{ draft: LyricsDraft | null }>(`/projects/${projectId}/lyrics-draft`).then(({ draft }) => {
      if (cancelled || !draft) return
      restored = true
      setDraftRestored(true)
      setSourceAssetId(draft.source_asset_id || initialSourceAssetId)
      setBackgroundAssetId(draft.background_asset_id || initialBackgroundAssetId)
      setAspectRatio(draft.aspect_ratio || '16:9')
      setTextPosition(draft.text_position === 'screen-center' ? 'screen-center' : 'lower-third')
      setLyricsBox({
        x: draft.lyrics_box_x ?? DEFAULT_LYRICS_BOX.x,
        y: draft.lyrics_box_y ?? DEFAULT_LYRICS_BOX.y,
        width: draft.lyrics_box_width ?? DEFAULT_LYRICS_BOX.width,
        height: draft.lyrics_box_height ?? DEFAULT_LYRICS_BOX.height,
      })
      setFontColor(draft.font_color || '#FFFFFF')
      setOutlineColor(draft.outline_color || '#081522')
      setAudioEnhancement(Boolean(draft.audio_enhancement))
      setBassGainDb(Number(draft.bass_gain_db) || 0)
      setLyricsText(draft.lyrics_text || '')
      setTimedText(draft.timed_text || '')
      setDuration(draft.duration || 0)
      setCues(draft.cues || [])
      setDraftUpdatedAt(draft.updated_at)
      setSampleTimingLoaded(true)
      setNotice(`Restored the saved lyrics draft${draft.updated_at ? ` from ${new Date(draft.updated_at).toLocaleString()}` : ''}.`)
    }).catch((error) => {
      failed = true
      if (!cancelled) setProblem((error as Error).message)
    }).finally(() => {
      if (cancelled) return
      setDraftLoaded(true)
      if (!restored && !failed) setDraftSaveStatus('saved')
      if (failed) setDraftSaveStatus('error')
    })
    return () => { cancelled = true }
  }, [initialBackgroundAssetId, initialSourceAssetId, projectId])

  useEffect(() => {
    if (syncSourceSwitch.current) {
      syncSourceSwitch.current = false
      return
    }
    if (cleanupSourceSwitch.current) {
      cleanupSourceSwitch.current = false
      return
    }
    assistantRevision.current += 1
    setAssistantSuggestions(null)
    cleanupRevision.current += 1
    cleanupAbort.current?.abort()
    cleanupAbort.current = null
    setCleanupSuggestions(null)
    setCleanupText('')
    syncRevision.current += 1
    setSyncSuggestions(null)
    syncAbort.current?.abort()
    syncAbort.current = null
  }, [lyricsText, cues, sourceAssetId, sourceFile])

  useEffect(() => {
    if (!sourceFile) { setSourceUrl(sourceAsset?.url || ''); return }
    const url = URL.createObjectURL(sourceFile)
    setSourceUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [sourceFile, sourceAsset?.url])

  useEffect(() => {
    if (!backgroundFile) { setBackgroundUrl(backgroundAsset?.url || ''); return }
    const url = URL.createObjectURL(backgroundFile)
    setBackgroundUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [backgroundFile, backgroundAsset?.url])

  useEffect(() => {
    const toggleTrackPlayback = (event: KeyboardEvent) => {
      if (event.code !== 'Space' || event.repeat || event.altKey || event.ctrlKey || event.metaKey) return
      const target = event.target
      if (target instanceof HTMLElement && (target.isContentEditable || target.matches('input, textarea, select, [role="textbox"]'))) return
      const player = playbackAudioRef.current || playbackVideoRef.current
      if (!player || target === player) return
      event.preventDefault()
      if (player.paused) {
        void player.play().catch(() => setProblem('The track could not start. Use the player controls to try again.'))
      } else {
        player.pause()
      }
    }
    window.addEventListener('keydown', toggleTrackPlayback)
    return () => window.removeEventListener('keydown', toggleTrackPlayback)
  }, [])

  useEffect(() => {
    if (!draftLoaded) return
    if (draftRestored) { setSampleTimingLoaded(true); return }
    if (!initialSrtUrl) { setSampleTimingLoaded(true); return }
    let cancelled = false
    fetch(initialSrtUrl, { credentials: 'same-origin' }).then((response) => {
      if (!response.ok) throw new Error('Could not load the existing lyric timing')
      return response.text()
    }).then((text) => {
      if (cancelled) return
      const savedCues = lyricsToCues(text, 86400)
      if (savedCues.length) {
        const savedLyrics = savedCues.flatMap((cue) => [cue.line1, cue.line2].filter(Boolean)).join('\n')
        setCues(savedCues)
        setLyricsText(savedLyrics)
        setTimedText(savedLyrics)
        setNotice('Loaded the sample timing. Play the track and adjust any cue that needs a closer sync.')
      }
    }).catch(() => undefined).finally(() => {
      if (!cancelled) setSampleTimingLoaded(true)
    })
    return () => { cancelled = true }
  }, [draftLoaded, draftRestored, initialSrtUrl, initialLyrics])

  useEffect(() => {
    if (!sampleTimingLoaded || draftRestored || !duration || !initialLyrics.trim() || initialSrtUrl || timingPrefilled.current) return
    if (!/\d{2}:\d{2}:\d{2}[,.]\d{3}\s*-->/.test(initialLyrics)) return
    const imported = lyricsToCues(initialLyrics, duration)
    if (!imported.length) return
    const plainLyrics = imported.flatMap((cue) => [cue.line1, cue.line2].filter(Boolean)).join('\n')
    timingPrefilled.current = true
    setLyricsText(plainLyrics)
    setCues(imported)
    setTimedText(plainLyrics)
    setNotice('Imported lyrics and timing are ready. Listen through and adjust any cue that needs a closer sync.')
  }, [draftRestored, duration, initialLyrics, initialSrtUrl, sampleTimingLoaded])

  useEffect(() => {
    if (!draftLoaded || !sampleTimingLoaded) return
    draftSaveRevision.current += 1
    setDraftSaveStatus('unsaved')
    const timer = window.setTimeout(() => { void saveLyricsDraft() }, 700)
    return () => window.clearTimeout(timer)
  }, [aspectRatio, audioEnhancement, backgroundAssetId, bassGainDb, cues, draftLoaded, duration, fontColor, lyricsBox, lyricsText, outlineColor, sampleTimingLoaded, saveLyricsDraft, sourceAssetId, textPosition, timedText])

  const beginLyricsBoxInteraction = (event: ReactPointerEvent<HTMLElement>, mode: 'move' | 'resize') => {
    if (event.button !== 0) return
    const stageRect = previewStageRef.current?.getBoundingClientRect()
    if (!stageRect || !stageRect.width || !stageRect.height) return
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    lyricsBoxInteraction.current = { mode, pointerId: event.pointerId, startX: event.clientX, startY: event.clientY, stageWidth: stageRect.width, stageHeight: stageRect.height, box: lyricsBox }
  }

  const moveLyricsBoxInteraction = (event: ReactPointerEvent<HTMLDivElement>) => {
    const interaction = lyricsBoxInteraction.current
    if (!interaction || interaction.pointerId !== event.pointerId) return
    const dx = (event.clientX - interaction.startX) / interaction.stageWidth * 100
    const dy = (event.clientY - interaction.startY) / interaction.stageHeight * 100
    const precision = (value: number) => Number(value.toFixed(1))
    if (interaction.mode === 'move') {
      setLyricsBox({ ...interaction.box, x: precision(Math.max(0, Math.min(100 - interaction.box.width, interaction.box.x + dx))), y: precision(Math.max(0, Math.min(100 - interaction.box.height, interaction.box.y + dy))) })
    } else {
      setLyricsBox({ ...interaction.box, width: precision(Math.max(18, Math.min(100 - interaction.box.x, interaction.box.width + dx))), height: precision(Math.max(14, Math.min(100 - interaction.box.y, interaction.box.height + dy))) })
    }
  }

  const endLyricsBoxInteraction = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (lyricsBoxInteraction.current?.pointerId === event.pointerId) lyricsBoxInteraction.current = null
  }

  const suggestLyricsColors = async () => {
    if (!backgroundUrl) {
      setFontColor('#FFFFFF')
      setOutlineColor('#081522')
      setNotice('Suggested white text with a dark outline for the generated background.')
      return
    }
    try {
      const image = new Image()
      image.crossOrigin = 'anonymous'
      await new Promise<void>((resolve, reject) => {
        image.onload = () => resolve()
        image.onerror = () => reject(new Error('The background could not be sampled.'))
        image.src = backgroundUrl
      })
      const [ratioW, ratioH] = aspectRatio.split(':').map(Number)
      const canvas = document.createElement('canvas')
      canvas.width = 400
      canvas.height = Math.round(canvas.width * ratioH / ratioW)
      const context = canvas.getContext('2d', { willReadFrequently: true })
      if (!context) throw new Error('Color sampling is unavailable in this browser.')
      const scale = Math.max(canvas.width / image.naturalWidth, canvas.height / image.naturalHeight)
      const drawWidth = image.naturalWidth * scale
      const drawHeight = image.naturalHeight * scale
      context.drawImage(image, (canvas.width - drawWidth) / 2, (canvas.height - drawHeight) / 2, drawWidth, drawHeight)
      let brightness = 0
      let samples = 0
      for (let row = 1; row <= 5; row += 1) {
        for (let column = 1; column <= 5; column += 1) {
          const x = Math.min(canvas.width - 1, Math.round(canvas.width * (lyricsBox.x + lyricsBox.width * column / 6) / 100))
          const y = Math.min(canvas.height - 1, Math.round(canvas.height * (lyricsBox.y + lyricsBox.height * row / 6) / 100))
          const [red, green, blue] = context.getImageData(x, y, 1, 1).data
          brightness += 0.2126 * red + 0.7152 * green + 0.0722 * blue
          samples += 1
        }
      }
      const lightPanel = brightness / samples >= 145
      setFontColor(lightPanel ? '#091522' : '#FFFFFF')
      setOutlineColor(lightPanel ? '#FFFFFF' : '#081522')
      setNotice(`Suggested ${lightPanel ? 'deep navy text with a light outline' : 'white text with a dark outline'} from the selected background.`)
      setProblem('')
    } catch (error) {
      setProblem(`Could not suggest colors: ${(error as Error).message}`)
    }
  }

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || busy) return
      void closeEditor()
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [busy, closeEditor])

  const currentCue = cues.find((cue) => currentTime >= cue.start && currentTime < cue.end)
  const hasText = cues.some((cue) => cue.line1.trim() || cue.line2.trim())
  const timingsValid = cues.length > 0 && cues.every((cue, index) => (cue.line1.trim() || cue.line2.trim()) && cue.start >= 0 && cue.end > cue.start && cue.end <= duration + 0.05 && (index === 0 || cue.start >= cues[index - 1].end - 0.001))
  const invalidateAssistant = () => {
    assistantRevision.current += 1
    setAssistantSuggestions(null)
    cleanupRevision.current += 1
    cleanupAbort.current?.abort()
    cleanupAbort.current = null
    setCleanupSuggestions(null)
    setCleanupText('')
    syncRevision.current += 1
    setSyncSuggestions(null)
    syncAbort.current?.abort()
    syncAbort.current = null
  }

  const editCue = (index: number, patch: Partial<LyricsCue>) => {
    invalidateAssistant()
    const next = cues.map((cue, cueIndex) => cueIndex === index ? { ...cue, ...patch } : cue)
    setCues(next)
    if (patch.line1 !== undefined || patch.line2 !== undefined) {
      const nextLyrics = next.flatMap((cue) => [cue.line1, cue.line2].filter(Boolean)).join('\n')
      setLyricsText(nextLyrics)
      setTimedText(nextLyrics)
    }
  }

  const addLyricCue = () => {
    if (!duration || !cues.length) return
    const next = cues.map((cue) => ({ ...cue }))
    const playhead = Math.min(duration, Math.max(0, currentTime))
    const preferredLength = 2.5
    const minimumLength = 0.4
    const emptyCue = (start: number, end: number): LyricsCue => ({ line1: '', line2: '', start: Number(start.toFixed(2)), end: Number(end.toFixed(2)) })
    const containingIndex = next.findIndex((cue) => playhead >= cue.start && playhead < cue.end)

    if (containingIndex >= 0) {
      const existing = next[containingIndex]
      const available = existing.end - existing.start
      if (available < minimumLength * 2) {
        setProblem('This cue is too short to split. Pause in a gap or adjust a neighboring cue first.')
        return
      }
      if (playhead - existing.start >= minimumLength && existing.end - playhead >= minimumLength) {
        const originalEnd = existing.end
        existing.end = playhead
        next.splice(containingIndex + 1, 0, emptyCue(playhead, originalEnd))
      } else if (playhead - existing.start < minimumLength) {
        const insertedEnd = Math.min(existing.end - minimumLength, existing.start + preferredLength)
        next.splice(containingIndex, 0, emptyCue(existing.start, insertedEnd))
        existing.start = insertedEnd
      } else {
        const originalEnd = existing.end
        const insertedStart = Math.max(existing.start + minimumLength, originalEnd - preferredLength)
        existing.end = insertedStart
        next.splice(containingIndex + 1, 0, emptyCue(insertedStart, originalEnd))
      }
    } else {
      const insertAt = next.findIndex((cue) => cue.start > playhead)
      const following = insertAt < 0 ? null : next[insertAt]
      const previous = insertAt < 0 ? next[next.length - 1] : next[insertAt - 1]
      const gapStart = previous?.end ?? 0
      const gapEnd = following?.start ?? duration
      let start = Math.max(playhead, gapStart)
      let end = Math.min(gapEnd, start + preferredLength)

      if (end - start < minimumLength) {
        if (following && following.end - following.start >= minimumLength * 2) {
          start = following.start
          end = Math.min(following.end - minimumLength, start + preferredLength)
          following.start = end
        } else if (previous && previous.end - previous.start >= minimumLength * 2) {
          end = previous.end
          start = Math.max(previous.start + minimumLength, end - preferredLength)
          previous.end = start
        } else {
          setProblem('There is not enough room for another cue here. Adjust a neighboring cue timing first.')
          return
        }
      }
      next.splice(insertAt < 0 ? next.length : insertAt, 0, emptyCue(start, end))
    }

    invalidateAssistant()
    setCues(next)
    setProblem('')
    setNotice(`Blank lyric cue inserted near ${showLyricTime(playhead)}. Add the missing words, then refine its in/out times.`)
  }

  const insertLyricCueBetween = (index: number) => {
    if (!duration || index < 0 || index >= cues.length - 1) return
    const next = cues.map((cue) => ({ ...cue }))
    const previous = next[index]
    const following = next[index + 1]
    const minimumLength = 0.4
    const preferredLength = 2.5
    const gapStart = previous.end
    const gap = Math.max(0, following.start - gapStart)
    const availableFromFollowing = Math.max(0, following.end - Math.max(gapStart, following.start) - minimumLength)
    const length = Math.min(preferredLength, gap + availableFromFollowing)
    let start = gapStart
    let end = start + length

    if (length < minimumLength) {
      const availableFromPrevious = previous.end - previous.start - minimumLength
      if (availableFromPrevious < minimumLength) {
        setProblem('There is not enough room between these cues. Adjust a neighboring cue timing first.')
        return
      }
      end = previous.end
      start = end - Math.min(preferredLength, availableFromPrevious)
      previous.end = start
    } else if (end > following.start) {
      following.start = end
    }

    next.splice(index + 1, 0, {
      line1: '',
      line2: '',
      start: Number(start.toFixed(2)),
      end: Number(end.toFixed(2)),
    })
    invalidateAssistant()
    setCues(next)
    setProblem('')
    setNotice(`Blank lyric cue inserted between cues ${index + 1} and ${index + 2}. Add the missing words, then refine its in/out times.`)
  }

  const askLyricAssistant = async () => {
    if (cleanupBusy || cleanupSuggestions) { setProblem('Apply or discard the Qwen lyric cleanup before formatting cues.'); return }
    if (syncBusy || syncSuggestions) { setProblem('Apply or discard the lyric timing suggestions before requesting formatting.'); return }
    if (!model || !models.includes(model)) { setProblem('Connect a local Ollama model before asking for lyric suggestions.'); return }
    if (!cues.length) { setProblem('Build or import lyric timing before asking for suggestions.'); return }
    const revisionAtStart = assistantRevision.current
    const sourceCues = cues.map((cue) => ({ ...cue }))
    setAssistantBusy(true)
    setAssistantSuggestions(null)
    setProblem('')
    setNotice('')
    const controller = new AbortController()
    assistantAbort.current = controller
    try {
      const result = await api<{ model: string; cues: LyricsCue[]; skipped_cues?: number[] }>(`/projects/${projectId}/lyrics-assist`, { ...json({ model, cues: sourceCues }), signal: controller.signal })
      if (assistantRevision.current !== revisionAtStart) {
        setNotice('Lyrics changed while suggestions were being prepared. Run the assistant again to review the current cues.')
        return
      }
      const hasChanges = result.cues.some((cue, index) => cue.line1 !== sourceCues[index]?.line1 || cue.line2 !== sourceCues[index]?.line2)
      const warning = result.skipped_cues?.length
        ? `Qwen's formatting for cue${result.skipped_cues.length === 1 ? '' : 's'} ${result.skipped_cues.join(', ')} was skipped because it did not pass the wording and cue checks. Those originals are unchanged.`
        : ''
      if (!hasChanges) {
        setNotice(warning || `${result.model} found no formatting changes. Your words and timings are already intact.`)
      } else {
        setAssistantSuggestions({ ...result, warning })
      }
    } catch (error) {
      if ((error as Error).name !== 'AbortError') setProblem((error as Error).message)
    } finally {
      if (assistantAbort.current === controller) assistantAbort.current = null
      setAssistantBusy(false)
    }
  }

  const reviewLyricsWithQwen = async () => {
    if (cleanupBusy || assistantBusy || syncBusy || cleanupSuggestions || syncSuggestions || assistantSuggestions) {
      setProblem('Finish or dismiss the current lyric review before starting another one.')
      return
    }
    if (!model || !models.includes(model) || !model.toLowerCase().includes('qwen')) {
      setProblem('Select an available Qwen model in the studio model menu first.')
      return
    }
    if (!hasSource || !sourceAssetId && !sourceFile) {
      setProblem('Choose a saved audio or video track before reviewing lyrics.')
      return
    }
    if (!lyricsText.trim()) {
      setProblem('Paste or load the lyric sheet before reviewing it.')
      return
    }
    const revisionAtStart = cleanupRevision.current
    setCleanupBusy(true)
    setCleanupSuggestions(null)
    setCleanupText('')
    setProblem('')
    setNotice('Whisper is transcribing the song locally; Qwen will compare the lyric sheet next.')
    const controller = new AbortController()
    cleanupAbort.current = controller
    try {
      const result = await onCleanup(sourceFile, sourceAssetId || null, model, lyricsText, controller.signal, (assetId) => {
        cleanupSourceSwitch.current = true
        setSourceAssetId(assetId)
        setSourceFile(null)
      })
      if (cleanupRevision.current !== revisionAtStart) {
        setNotice('The lyrics or track changed during review. Run Qwen again to compare the current draft.')
        return
      }
      setCleanupText(result.cleaned_lyrics.join('\n'))
      setCleanupSuggestions(result)
      const added = result.added_lyrics.length
      const removed = result.removed_labels.length
      setNotice(`Qwen prepared a review: ${added} possible missing ${added === 1 ? 'line' : 'lines'} and ${removed} section ${removed === 1 ? 'label' : 'labels'} removed. Check the lyrics before applying.`)
    } catch (error) {
      if ((error as Error).name !== 'AbortError') setProblem((error as Error).message)
    } finally {
      if (cleanupAbort.current === controller) cleanupAbort.current = null
      setCleanupBusy(false)
    }
  }

  const applyLyricsCleanup = () => {
    const cleanedText = cleanupText.trim()
    if (!cleanupSuggestions || !cleanedText) return
    const nextCues = lyricsToCues(cleanedText, duration)
    if (!nextCues.length) {
      setProblem('Qwen did not leave enough lyric text to build cues. Review the suggestion before applying.')
      return
    }
    invalidateAssistant()
    syncSourceSwitch.current = true
    setLyricsText(cleanedText)
    setTimedText(cleanedText)
    setCues(nextCues)
    setCleanupSuggestions(null)
    setCleanupText('')
    setProblem('')
    setNotice('Cleaned lyrics applied. Matching them to the track now; review the timing suggestions before exporting.')
    void syncLyrics(true, nextCues, cleanedText)
  }

  const insertSuggestedLyric = (line: string) => {
    const textarea = cleanupLyricsTextarea.current
    const start = textarea?.selectionStart ?? cleanupText.length
    const end = textarea?.selectionEnd ?? cleanupText.length
    const needsLeadingBreak = start > 0 && cleanupText[start - 1] !== '\n'
    const needsTrailingBreak = end < cleanupText.length && cleanupText[end] !== '\n'
    const insertion = `${needsLeadingBreak ? '\n' : ''}${line}${needsTrailingBreak ? '\n' : ''}`
    const next = `${cleanupText.slice(0, start)}${insertion}${cleanupText.slice(end)}`
    setCleanupText(next)
    requestAnimationFrame(() => {
      const cursor = start + insertion.length
      textarea?.focus()
      textarea?.setSelectionRange(cursor, cursor)
    })
  }

  const syncLyrics = async (autoCue = false, cueOverride?: LyricsCue[], lyricsOverride = lyricsText) => {
    if (cleanupBusy || cleanupSuggestions) { setProblem('Apply or discard the Qwen lyric cleanup before syncing cue timings.'); return }
    if (assistantBusy || assistantSuggestions) { setProblem('Apply or discard lyric formatting suggestions before syncing the track.'); return }
    if (!hasSource || !duration) { setProblem('Choose a track and wait for its length to load before syncing.'); return }
    const sourceCues = (cueOverride || cues).map((cue) => ({ ...cue }))
    if (!sourceCues.length || (!autoCue && timedText !== lyricsText)) { setProblem('Build or import lyric timing before syncing.'); return }
    const revisionAtStart = syncRevision.current
    setSyncBusy(true)
    setSyncSuggestions(null)
    setProblem('')
    setNotice(autoCue ? 'Finding each lyric in the full song…' : '')
    const controller = new AbortController()
    syncAbort.current = controller
    try {
      const result = await onSync(sourceFile, sourceAssetId || null, sourceCues, controller.signal, (assetId) => {
        syncSourceSwitch.current = true
        setSourceAssetId(assetId)
        setSourceFile(null)
      }, autoCue)
      if (syncRevision.current !== revisionAtStart) {
        setNotice('Lyrics or track changed during sync. Run it again to review current cues.')
        return
      }
      if (autoCue) {
        syncSourceSwitch.current = true
        setCues(sourceCues)
        setTimedText(lyricsOverride)
      }
      const hasChanges = result.cues.some((cue, index) => cue.status === 'matched' && (Math.abs(cue.start - (sourceCues[index]?.start ?? cue.start)) > 0.05 || Math.abs(cue.end - (sourceCues[index]?.end ?? cue.end)) > 0.05))
      if (!hasChanges) {
        if (autoCue && result.cues.some((cue) => cue.status === 'low-confidence')) {
          setSyncSuggestions(result)
          setNotice(`${result.model} matched ${result.matched_cues} lyric cues. Review the uncertain cues; their rough timings have been kept.`)
        } else {
          setNotice(autoCue
            ? `${result.model} matched ${result.matched_cues} lyric cues to the song. No confident timing changes were needed.`
            : `${result.model} found ${result.matched_cues} reliable cue matches. Their timings are already close; uncertain cues were left unchanged.`)
        }
      } else {
        setSyncSuggestions(result)
        if (autoCue) setNotice(`${result.model} found ${result.matched_cues} lyric cues across the song. Review the suggested timings before applying them.`)
      }
    } catch (error) {
      if ((error as Error).name !== 'AbortError') {
        if (autoCue) {
          syncSourceSwitch.current = true
          setCues(sourceCues)
          setTimedText(lyricsOverride)
        }
        setProblem((error as Error).message)
      }
    } finally {
      if (syncAbort.current === controller) syncAbort.current = null
      setSyncBusy(false)
    }
  }

  const applySyncSuggestions = () => {
    if (!syncSuggestions || syncSuggestions.cues.length !== cues.length) return
    const nextCues = cues.map((cue, index) => {
      const suggestion = syncSuggestions.cues[index]
      return suggestion?.status === 'matched' ? { ...cue, start: suggestion.start, end: suggestion.end } : cue
    })
    const adjusted = syncSuggestions.cues.filter((suggestion, index) => suggestion.status === 'matched' && (Math.abs(suggestion.start - cues[index].start) > 0.05 || Math.abs(suggestion.end - cues[index].end) > 0.05)).length
    const leftUnchanged = syncSuggestions.cues.length - syncSuggestions.matched_cues
    setCues(nextCues)
    setNotice(`${adjusted} cue ${adjusted === 1 ? 'timing' : 'timings'} synced to the audio. ${leftUnchanged ? `${leftUnchanged} uncertain ${leftUnchanged === 1 ? 'cue was' : 'cues were'} left unchanged.` : 'Review the preview before exporting.'}`)
    setSyncSuggestions(null)
  }

  const applyAssistantSuggestions = () => {
    if (!assistantSuggestions || assistantSuggestions.cues.length !== cues.length) return
    assistantRevision.current += 1
    const nextCues = cues.map((cue, index) => ({ ...cue, line1: assistantSuggestions.cues[index].line1, line2: assistantSuggestions.cues[index].line2 }))
    const nextLyrics = nextCues.flatMap((cue) => [cue.line1, cue.line2].filter(Boolean)).join('\n')
    setCues(nextCues)
    setLyricsText(nextLyrics)
    setTimedText(nextLyrics)
    setNotice(`${assistantSuggestions.model} suggestions applied. Existing cue times were preserved.${assistantSuggestions.warning ? ` ${assistantSuggestions.warning}` : ''}`)
    setAssistantSuggestions(null)
  }

  const buildTiming = () => {
    if (cleanupBusy || cleanupSuggestions) { setProblem('Apply or discard the Qwen lyric cleanup before building cue timings.'); return }
    if (!hasSource) { setProblem('Choose an MP3 or MP4 first.'); return }
    if (!duration) { setProblem('Wait for the song length to load, then time the lyrics.'); return }
    if (!lyricsText.trim()) { setProblem('Paste your lyrics or load a lyrics file first.'); return }
    const next = lyricsToCues(lyricsText, duration)
    if (!next.length) { setProblem('No usable lyrics or timestamps were found in that file.'); return }
    invalidateAssistant()
    void syncLyrics(true, next, lyricsText)
  }

  const loadLyricsFile = async (file?: File) => {
    if (!file) return
    invalidateAssistant()
    setLyricsText(await file.text())
    setCues([])
    setAssistantSuggestions(null)
    setTimedText('')
    setProblem('')
    setNotice(`${file.name} loaded. Build timing to create the preview.`)
  }

  const submit = async () => {
    if (cleanupBusy || cleanupSuggestions) { setProblem('Apply or discard the Qwen lyric cleanup before exporting.'); return }
    if (syncBusy || syncSuggestions) { setProblem('Apply or discard the lyric timing suggestions before exporting.'); return }
    if (assistantBusy || assistantSuggestions) { setProblem('Apply or discard the local assistant suggestions before exporting.'); return }
    if (!hasSource) { setProblem('Choose an MP3 or MP4 first.'); return }
    if (!duration) { setProblem('The song length is not available yet.'); return }
    if (timedText !== lyricsText) { setProblem('Lyrics changed. Build timing again before export.'); return }
    if (!hasText) { setProblem('Add at least one lyric line before export.'); return }
    if (!timingsValid) { setProblem('Check cue timings. Cues must fit the track and may not overlap.'); return }
    setProblem('')
    setBusy(true)
    try { await onExport(sourceFile, sourceAssetId || null, backgroundFile, backgroundAssetId || null, cues, aspectRatio, textPosition, lyricsBox, fontColor, outlineColor, audioEnhancement, bassGainDb) }
    finally { setBusy(false) }
  }

  return <div className={`lyrics-editor-overlay ${hasSource ? (isVideoSource ? 'lyrics-editor-has-video' : 'lyrics-editor-has-audio') : ''}`} role="dialog" aria-modal="true" aria-labelledby="lyrics-editor-title">
    <header className="lyrics-editor-topbar">
      <button className="icon-button lyrics-back" onClick={closeEditor} disabled={busy} aria-label="Close lyrics editor"><Icon name="back" size={18} /></button>
      <div className="lyrics-editor-heading"><span className="eyebrow"><span className="eyebrow-line" /> NEW EXPORT</span><h1 id="lyrics-editor-title">Lyrics video</h1><p>Turn a song into a still-backed video with lyrics timed to the track.</p></div>
      <div className="lyrics-header-actions">
        <span className={`lyrics-draft-status lyrics-draft-${draftSaveStatus}`} role="status" title={draftUpdatedAt ? `Last saved ${new Date(draftUpdatedAt).toLocaleString()}` : undefined}>{draftSaveStatus === 'loading' ? 'Loading…' : draftSaveStatus === 'saving' ? 'Saving…' : draftSaveStatus === 'error' ? 'Save failed' : draftSaveStatus === 'unsaved' ? 'Unsaved' : 'Saved'}</span>
        <button className="small-secondary lyrics-save-button" onClick={() => void saveLyricsDraft(true)} disabled={!draftLoaded || !sampleTimingLoaded || draftSaveStatus === 'saving'}>Save <span>draft</span></button>
        <button className="primary-button lyrics-export-button" onClick={submit} disabled={busy || syncBusy || cleanupBusy || Boolean(cleanupSuggestions) || Boolean(syncSuggestions) || !hasSource || !cues.length || timedText !== lyricsText || !timingsValid}>{busy ? 'Uploading & queuing…' : 'Export lyrics video'} <Icon name="arrow" size={16} /></button>
      </div>
    </header>
    {sourceUrl && <div className={`lyrics-playback-dock ${isVideoSource ? 'lyrics-playback-video' : 'lyrics-playback-audio'}`} role="region" aria-label="Pinned track playback controls">
      <div className="lyrics-playback-info"><span>TRACK CONTROLS</span><b title={sourceFile?.name || sourceAsset?.original_name}>{sourceFile?.name || sourceAsset?.original_name || 'Selected track'}</b><small>{showLyricTime(currentTime)} / {duration ? showLyricTime(duration) : 'Reading duration…'} · Space toggles play/pause</small></div>
      <div className="lyrics-playback-media">
        {isVideoSource ? <video ref={playbackVideoRef} controls playsInline preload="metadata" src={sourceUrl} aria-label="Play, pause, or seek the source video" onLoadedMetadata={(event) => { const nextDuration = event.currentTarget.duration; if (Number.isFinite(nextDuration)) setDuration(nextDuration) }} onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)} /> : <audio ref={playbackAudioRef} controls preload="metadata" src={sourceUrl} aria-label="Play, pause, or seek the source track" onLoadedMetadata={(event) => { const nextDuration = event.currentTarget.duration; if (Number.isFinite(nextDuration)) setDuration(nextDuration) }} onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)} />}
      </div>
    </div>}
    <div className="lyrics-editor-layout">
      <main className="lyrics-editor-main">
        <section className="panel lyrics-setup-card">
          <div className="lyrics-step-heading"><span>01</span><div><h2>Choose your track</h2><p>Upload an MP3, or an MP4 with an audio track.</p></div></div>
          <input ref={sourceInput} className="visually-hidden" type="file" accept=".mp3,.mp4,.m4a,.wav,.aac,.flac,.ogg,audio/*,video/mp4" onChange={(event) => { const file = event.target.files?.[0]; invalidateAssistant(); setSourceFile(file || null); setSourceAssetId(''); setDuration(0); setCurrentTime(0); setCues([]); setTimedText(''); setProblem(''); setNotice(''); event.target.value = '' }} />
          <button className={`lyrics-file-drop ${sourceFile || sourceAsset ? 'lyrics-file-ready' : ''}`} onClick={() => sourceInput.current?.click()}><span className="lyrics-file-icon"><Icon name={isVideoSource ? 'film' : 'audio'} size={19} /></span><span><b>{sourceFile?.name || sourceAsset?.original_name || 'Select an MP3 or MP4'}</b><small>{sourceFile ? `${formatBytes(sourceFile.size)} · ${duration ? `${showLyricTime(duration)} long` : 'Reading track length…'}` : sourceAsset ? `${sourceAsset.media_type.toUpperCase()} already in this project${duration ? ` · ${showLyricTime(duration)} long` : ' · Reading track length…'}` : 'Audio from MP4 is used over your selected still background'}</small></span><span className="lyrics-file-action">{sourceFile || sourceAsset ? 'CHANGE' : 'BROWSE'}</span></button>
          {assets.some((asset) => asset.media_type === 'audio' || asset.media_type === 'video') && <select className="lyrics-existing-asset" aria-label="Use an existing song or video" value={sourceAssetId} onChange={(event) => { setSourceAssetId(event.target.value); setSourceFile(null); setDuration(0); setCurrentTime(0); setCues([]); setTimedText(''); setProblem(''); setNotice('') }}><option value="">Upload a new track instead</option>{assets.filter((asset) => asset.media_type === 'audio' || asset.media_type === 'video').map((asset) => <option key={asset.id} value={asset.id}>{asset.media_type.toUpperCase()} · {asset.original_name}</option>)}</select>}
          {sourceUrl && <p className="lyrics-player-hint">Use the pinned player above while reviewing and correcting cue timing.</p>}
        </section>

        <section className="panel lyrics-setup-card">
          <div className="lyrics-step-heading"><span>02</span><div><h2>Add lyrics & timing</h2><p>Paste plain lyrics, or import a timestamped .LRC / .SRT file.</p></div></div>
          <input ref={lyricInput} className="visually-hidden" type="file" accept=".txt,.lrc,.srt,text/plain,application/x-subrip" onChange={(event) => { void loadLyricsFile(event.target.files?.[0]); event.target.value = '' }} />
          <div className="lyrics-import-row"><span>LYRICS</span><button className="small-secondary" onClick={() => lyricInput.current?.click()}><Icon name="upload" size={14} /> Upload lyrics file</button></div>
          <textarea className="lyrics-textarea" aria-label="Lyrics text" value={lyricsText} onChange={(event) => { setLyricsText(event.target.value); invalidateAssistant(); setProblem(''); setNotice('') }} placeholder={'Paste one lyric line per row.\nWe will group them into cues; you can add line breaks in each cue.'} />
          <div className="lyrics-timing-toolbar"><span>{duration ? `Track length ${showLyricTime(duration)}` : 'Choose a track to read its length'}</span>{cues.length > 0 && <button className="small-secondary lyrics-add-cue" onClick={addLyricCue} disabled={!duration || cleanupBusy || Boolean(cleanupSuggestions)} title="Insert a blank cue at the current playhead"><Icon name="plus" size={13} /> Add lyric at {showLyricTime(currentTime)}</button>}<button className="small-secondary" onClick={buildTiming} disabled={!hasSource || !duration || !lyricsText.trim() || syncBusy || cleanupBusy || Boolean(cleanupSuggestions) || Boolean(syncSuggestions)}><Icon name="clock" size={14} /> Auto cue from audio</button></div>
          <div className="lyrics-assistant-row lyrics-sync-row">
            <div><b>RE-TIME THE FULL SONG</b><span>{syncBusy ? 'Matching the full lyric sequence locally. Long songs can take a few minutes.' : 'Whisper word timestamps are matched in lyric order, so repeated choruses stay in sequence. Review suggestions before applying.'}</span></div>
            <button className="small-secondary" onClick={() => void syncLyrics(true)} disabled={syncBusy || cleanupBusy || Boolean(cleanupSuggestions) || Boolean(syncSuggestions) || assistantBusy || Boolean(assistantSuggestions) || !hasSource || !duration || !cues.length || timedText !== lyricsText}>{syncBusy ? 'Matching lyrics…' : 'Re-time full song'}</button>
          </div>
          {syncSuggestions && <div className="lyrics-ai-review lyrics-sync-review">
            <div className="lyrics-ai-review-heading"><div><b>Review timing changes · {syncSuggestions.model}</b><span>{syncSuggestions.matched_cues} of {syncSuggestions.cues.length} cues matched ({syncSuggestions.language.toUpperCase()}). Apply updates the confident cues and keeps uncertain times unchanged.</span></div><button className="text-button" onClick={() => setSyncSuggestions(null)}>Discard</button></div>
            <div className="lyrics-ai-review-list">{syncSuggestions.cues.map((suggestion, index) => {
              const original = cues[index]
              const changed = Boolean(original && suggestion.status === 'matched' && (Math.abs(original.start - suggestion.start) > 0.05 || Math.abs(original.end - suggestion.end) > 0.05))
              if (!original || (suggestion.status === 'matched' && !changed)) return null
              return <div className={`lyrics-ai-review-item lyrics-sync-review-item ${suggestion.status === 'low-confidence' ? 'lyrics-sync-uncertain' : ''}`} key={index}><b>CUE {String(index + 1).padStart(2, '0')}</b><div><small>BEFORE</small><span>{showLyricTime(original.start)} – {showLyricTime(original.end)}</span></div><div><small>{suggestion.status === 'matched' ? 'SUGGESTED' : 'NEEDS REVIEW'}</small><span>{suggestion.status === 'matched' ? `${showLyricTime(suggestion.start)} – ${showLyricTime(suggestion.end)}` : [original.line1, original.line2].filter(Boolean).join(' / ')}</span></div><small className="lyrics-sync-confidence">{suggestion.matched_words}/{suggestion.total_words} words · {Math.round(suggestion.confidence * 100)}% confidence</small></div>
            })}</div>
            <button className="small-secondary lyrics-ai-apply" onClick={applySyncSuggestions}><Icon name="check" size={14} /> Apply matched timings</button>
          </div>}
          <div className="lyrics-assistant-row lyrics-cleanup-row">
            <div><b>CHECK LYRICS WITH QWEN</b><span>{cleanupBusy ? 'Whisper is reading the vocals; Qwen will compare the transcript with your lyric sheet.' : `Uses ${model && models.includes(model) ? model : 'a local Qwen model'} to remove copied section notes and suggest clearly missing sung lines. Repeats stay in order.`}</span></div>
            <button className="small-secondary" onClick={() => void reviewLyricsWithQwen()} disabled={cleanupBusy || assistantBusy || syncBusy || Boolean(cleanupSuggestions) || Boolean(syncSuggestions) || Boolean(assistantSuggestions) || !hasSource || !lyricsText.trim() || !model || !model.toLowerCase().includes('qwen')}><Icon name="spark" size={14} /> {cleanupBusy ? 'Listening & comparing…' : 'Review lyrics'}</button>
          </div>
          {cleanupSuggestions && <div className="lyrics-ai-review lyrics-cleanup-review">
            <div className="lyrics-ai-review-heading"><div><b>Qwen lyric cleanup · {cleanupSuggestions.model}</b><span>Compared with {cleanupSuggestions.transcript_model} ({cleanupSuggestions.transcript_language.toUpperCase()}) word timestamps. This is a suggestion; review the text before applying.</span></div><button className="text-button" onClick={() => { setCleanupSuggestions(null); setCleanupText('') }}>Discard</button></div>
            <div className="lyrics-cleanup-summary"><span><b>{cleanupSuggestions.removed_labels.length}</b> section labels removed</span><span><b>{cleanupSuggestions.added_lyrics.length}</b> possible lyric lines added</span></div>
            {cleanupSuggestions.removed_labels.length > 0 && <div className="lyrics-cleanup-change"><small>REMOVED NON-SUNG NOTES</small><span>{cleanupSuggestions.removed_labels.join(' · ')}</span></div>}
            {cleanupSuggestions.added_lyrics.length > 0 ? <div className="lyrics-cleanup-change lyrics-cleanup-added"><small>POSSIBLE MISSING LYRICS · CHECK THE AUDIO, THEN INSERT AT THE CURSOR</small>{cleanupSuggestions.added_lyrics.map((line, index) => <div className="lyrics-cleanup-addition" key={`${line}-${index}`}><span>{line}</span><small>{cleanupSuggestions.addition_evidence[index] || 'Whisper transcript evidence unavailable'}</small><button className="text-button" onClick={() => insertSuggestedLyric(line)}>Insert at cursor</button></div>)}</div> : <div className="lyrics-cleanup-empty">No missing line passed the transcript evidence check. The supplied sung lines are preserved.</div>}
            <label className="lyrics-cleanup-text-label"><span>CLEANED LYRICS · CLICK WHERE A LINE BELONGS, THEN INSERT IT ABOVE</span><textarea ref={cleanupLyricsTextarea} rows={14} value={cleanupText} onChange={(event) => setCleanupText(event.target.value)} /></label>
            {cleanupSuggestions.review_notes.length > 0 && <ul className="lyrics-cleanup-notes">{cleanupSuggestions.review_notes.map((note, index) => <li key={index}>{note}</li>)}</ul>}
            <button className="small-secondary lyrics-ai-apply" onClick={applyLyricsCleanup} disabled={!cleanupText.trim() || !duration}><Icon name="check" size={14} /> Apply lyrics & re-time audio</button>
          </div>}
          <div className="lyrics-assistant-row">
            <div><b>LOCAL LYRIC ASSISTANT</b><span>{model && models.includes(model) ? `Using ${model} · preserves words and cue timing` : 'Connect Ollama to get local formatting suggestions'}</span></div>
            <button className="small-secondary" onClick={askLyricAssistant} disabled={assistantBusy || syncBusy || Boolean(syncSuggestions) || !cues.length || !model || !models.includes(model)}><Icon name="wand" size={14} /> {assistantBusy ? 'Reviewing cues…' : 'Suggest formatting'}</button>
          </div>
          {assistantSuggestions && <div className="lyrics-ai-review">
            <div className="lyrics-ai-review-heading"><div><b>Review suggestions from {assistantSuggestions.model}</b><span>{assistantSuggestions.warning || 'Every word and cue time was checked and preserved.'}</span></div><button className="text-button" onClick={() => setAssistantSuggestions(null)}>Discard</button></div>
            <div className="lyrics-ai-review-list">{assistantSuggestions.cues.map((suggestion, index) => {
              const original = cues[index]
              if (!original || (original.line1 === suggestion.line1 && original.line2 === suggestion.line2)) return null
              return <div className="lyrics-ai-review-item" key={index}><b>CUE {String(index + 1).padStart(2, '0')}</b><div><small>BEFORE</small><span>{[original.line1, original.line2].filter(Boolean).join(' / ')}</span></div><div><small>SUGGESTED</small><span>{[suggestion.line1, suggestion.line2].filter(Boolean).join(' / ')}</span></div></div>
            })}</div>
            <button className="small-secondary lyrics-ai-apply" onClick={applyAssistantSuggestions}><Icon name="check" size={14} /> Apply suggestions</button>
          </div>}
          {notice && <div className="lyrics-notice"><Icon name="check" size={13} /> {notice}</div>}
          {problem && <div className="lyrics-problem" role="alert">{problem}</div>}
          {cues.length > 0 && <div className="lyrics-cue-list">
            {cues.map((cue, index) => <div className="lyrics-cue-group" key={index}>
              <article className="lyrics-cue-card">
              <div className="lyrics-cue-top"><span className="lyrics-cue-number">{String(index + 1).padStart(2, '0')}</span><span className="lyrics-cue-range">{showLyricTime(cue.start)} — {showLyricTime(cue.end)}</span></div>
              <label><span>TEXT 1</span><textarea rows={2} value={cue.line1} maxLength={360} onChange={(event) => editCue(index, { line1: event.target.value })} aria-label={`Cue ${index + 1}, text block 1`} /></label>
              <label><span>TEXT 2</span><textarea rows={2} value={cue.line2} maxLength={360} onChange={(event) => editCue(index, { line2: event.target.value })} placeholder="Optional additional lyrics" aria-label={`Cue ${index + 1}, text block 2`} /></label>
              <div className="lyrics-cue-time-row">
                <label><span>IN · SEC</span><input type="number" min="0" max={duration || undefined} step="0.1" value={cue.start} onChange={(event) => editCue(index, { start: Number(event.target.value) })} /></label>
                <button className="cue-mark-button" onClick={() => editCue(index, { start: Number(currentTime.toFixed(2)) })} title="Set cue start to the current playhead">Set in · {showLyricTime(currentTime)}</button>
                <label><span>OUT · SEC</span><input type="number" min="0" max={duration || undefined} step="0.1" value={cue.end} onChange={(event) => editCue(index, { end: Number(event.target.value) })} /></label>
                <button className="cue-mark-button" onClick={() => editCue(index, { end: Number(currentTime.toFixed(2)) })} title="Set cue end to the current playhead">Set out</button>
              </div>
              </article>
              {index < cues.length - 1 && <button className="lyrics-insert-between" onClick={() => insertLyricCueBetween(index)} aria-label={`Insert a missing lyric between cue ${index + 1} and cue ${index + 2}`} title="Insert a blank cue between these lyrics"><span><Icon name="plus" size={12} /> Insert lyric here</span></button>}
            </div>)}
          </div>}
          {cues.length > 0 && !timingsValid && <div className="lyrics-problem" role="alert">Every cue needs lyric text. Timing ranges must stay within the track and cannot overlap.</div>}
          {cues.length > 0 && <div className="lyrics-timing-footnote">Tip: play the track, then use Set in / Set out to sync a line to the playhead.</div>}
        </section>

        <section className="panel lyrics-setup-card">
          <div className="lyrics-step-heading"><span>03</span><div><h2>Pick a still background</h2><p>Bring your own image or let RayVidz create a moody backdrop.</p></div></div>
          <input ref={backgroundInput} className="visually-hidden" type="file" accept="image/png,image/jpeg,image/webp,image/bmp" onChange={(event) => { setBackgroundFile(event.target.files?.[0] || null); setBackgroundAssetId(''); event.target.value = '' }} />
          <div className="lyrics-background-row"><div className={`lyrics-background-swatch ${backgroundUrl ? 'has-background' : ''}`} style={backgroundUrl ? { backgroundImage: `url("${backgroundUrl}")` } : undefined}><span>{backgroundUrl ? 'STILL IMAGE' : 'AUTO'}</span></div><div className="lyrics-background-copy"><b>{backgroundFile?.name || backgroundAsset?.original_name || 'Midnight haze · created for you'}</b><small>{backgroundFile ? `${formatBytes(backgroundFile.size)} · used as a still image` : backgroundAsset ? 'Saved still image from this project' : 'A generated, still color wash fills the frame.'}</small></div><button className="small-secondary" onClick={() => backgroundInput.current?.click()}><Icon name="image" size={14} /> {backgroundFile || backgroundAsset ? 'Change' : 'Add image'}</button></div>
          {assets.some((asset) => asset.media_type === 'image') && <select className="lyrics-existing-asset lyrics-existing-background" aria-label="Use a still image already in this project" value={backgroundAssetId} disabled={Boolean(backgroundFile)} onChange={(event) => setBackgroundAssetId(event.target.value)}><option value="">Use the generated background</option>{assets.filter((asset) => asset.media_type === 'image').map((asset) => <option key={asset.id} value={asset.id}>{asset.original_name}</option>)}</select>}
          {(backgroundFile || backgroundAsset) && <button className="text-button lyrics-remove-background" onClick={() => { setBackgroundFile(null); setBackgroundAssetId('') }}>Use generated background</button>}
          <div className="lyrics-format-row"><label htmlFor="lyrics-format">VIDEO FORMAT</label><select id="lyrics-format" value={aspectRatio} onChange={(event) => setAspectRatio(event.target.value)}><option value="16:9">Landscape · 16:9</option><option value="9:16">Portrait · 9:16</option><option value="1:1">Square · 1:1</option><option value="4:3">Classic · 4:3</option></select><span>H.264 MP4 · 30 FPS</span></div>
          <div className="lyrics-box-controls"><div><b>LYRICS AREA</b><span>Drag the outlined box to move it. Drag its corner to resize. The guide stays out of the export.</span></div><button className="small-secondary" onClick={() => { setLyricsBox(DEFAULT_LYRICS_BOX); setTextPosition('screen-center') }}>Reset area</button></div>
          <section className="lyrics-audio-finish"><div className="lyrics-audio-finish-heading"><b>AUDIO FINISH</b><span>Leave both at neutral settings to keep the source sound unchanged.</span></div><label className="lyrics-audio-enhance"><input type="checkbox" checked={audioEnhancement} onChange={(event) => setAudioEnhancement(event.target.checked)} /><span><b>Normalize loudness</b><small>Targets a consistent level and limits peaks for video playback.</small></span></label><label className="lyrics-bass-control"><span><b>BASS</b><small>{bassGainDb > 0 ? `+${bassGainDb.toFixed(1)}` : bassGainDb.toFixed(1)} dB · centered near 90 Hz</small></span><input type="range" min="-4" max="4" step="0.5" value={bassGainDb} onChange={(event) => setBassGainDb(Number(event.target.value))} aria-label="Bass adjustment in decibels" /></label></section>
        </section>
      </main>

      <aside className="lyrics-editor-side">
        <section className="panel lyrics-preview-card">
          <div className="lyrics-preview-heading"><div><h2>Live lyrics preview</h2><p>Scrub the track and adjust the lyrics area.</p></div><span className="monitor-label"><i className="monitor-dot" /> PREVIEW</span></div>
          <div ref={previewStageRef} className={`lyrics-preview-stage ratio-${aspectRatio.replace(':', '-')} position-${textPosition}`} onPointerMove={moveLyricsBoxInteraction} onPointerUp={endLyricsBoxInteraction} onPointerCancel={endLyricsBoxInteraction}>
            {backgroundUrl && <img src={backgroundUrl} alt="Selected still background" />}
            <div className="lyrics-stage-shade" />
            <div className="lyrics-box-guide" style={{ left: `${lyricsBox.x}%`, top: `${lyricsBox.y}%`, width: `${lyricsBox.width}%`, height: `${lyricsBox.height}%` }} onPointerDown={(event) => beginLyricsBoxInteraction(event, 'move')} aria-label="Drag to move the lyrics area" title="Drag to move the lyrics area"><span className="lyrics-box-guide-label">LYRICS AREA</span><button type="button" className="lyrics-box-resize" onPointerDown={(event) => { event.stopPropagation(); beginLyricsBoxInteraction(event, 'resize') }} aria-label="Drag to resize the lyrics area" title="Drag to resize" /></div>
          <div className="lyrics-preview-copy" style={{ left: `${lyricsBox.x}%`, top: `${lyricsBox.y}%`, width: `${lyricsBox.width}%`, height: `${lyricsBox.height}%`, color: fontColor, WebkitTextStroke: `0.55px ${outlineColor}` }}><span>{currentCue?.line1 || (!cues.length ? 'Your lyrics will appear here' : '')}</span>{(currentCue?.line2 || !cues.length) && <span>{currentCue?.line2 || 'A second line sits below'}</span>}</div>
            <div className="lyrics-stage-time">{showLyricTime(currentTime)} <i>/</i> {duration ? showLyricTime(duration) : '00:00.0'}</div>
          </div>
          <div className="lyrics-preview-caption"><span><i className="status-dot" /> DRAGGABLE LYRICS AREA · {lyricsBox.width.toFixed(0)}% × {lyricsBox.height.toFixed(0)}%</span><span>{aspectRatio}</span></div>
          <div className="lyrics-color-controls"><label><span>LYRIC COLOR</span><input type="color" value={fontColor} onChange={(event) => setFontColor(event.target.value.toUpperCase())} /></label><label><span>OUTLINE</span><input type="color" value={outlineColor} onChange={(event) => setOutlineColor(event.target.value.toUpperCase())} /></label><button className="small-secondary" onClick={() => void suggestLyricsColors()}><Icon name="spark" size={13} /> Suggest from background</button></div>
          <div className="lyrics-preview-tip">Your MP3 or MP4 supplies the sound. The exported video holds on the still image while each cue appears.</div>
        </section>
        <section className="lyrics-export-note"><span className="section-icon accent-icon"><Icon name="film" size={17} /></span><div><b>Ready when the timing feels right</b><p>Lyrics burn into the MP4 and a matching .SRT caption file is saved alongside it.</p></div></section>
      </aside>
    </div>
  </div>
}

function AuthGate({ value, busy, onChange, onSubmit }: { value: string; busy: boolean; onChange: (value: string) => void; onSubmit: (event: FormEvent) => void }) {
  return <main className="auth-shell"><form className="auth-card" onSubmit={onSubmit}><div className="auth-brand"><div className="brand-mark"><span>R</span></div><div><b>RAYVIDZ</b><small>PRIVATE VIDEO STUDIO</small></div></div><div className="eyebrow"><span className="eyebrow-line" /> TRUSTED NETWORK ACCESS</div><h1>Welcome to<br /><span>your studio.</span></h1><p>This RAYVIDZ host is shared on a private network. Enter the access token set on the host computer to continue.</p><label className="field-label" htmlFor="rayvidz-token">STUDIO ACCESS TOKEN</label><input id="rayvidz-token" className="modal-input" type="password" autoComplete="current-password" value={value} onChange={(event) => onChange(event.target.value)} required /><button className="primary-button auth-submit" type="submit" disabled={busy}>{busy ? 'Connecting…' : 'Connect to studio'} <Icon name="arrow" size={16} /></button><div className="modal-private"><span className="status-dot" /> The studio is available to trusted network devices only</div></form></main>
}

function Dashboard({ projects, overview, storageReport, onCreate, onOpen, onOpenLibrary, onOpenMonitor, onOpenStorage }: { projects: Project[]; overview: HubOverview | null; storageReport: StorageReport | null; onCreate: () => void; onOpen: (id: string) => void; onOpenLibrary: () => void; onOpenMonitor: () => void; onOpenStorage: () => void }) {
  return <section className="dashboard-view">
    <div className="dashboard-hero">
      <div className="hero-copy"><div className="eyebrow"><span className="eyebrow-line" /> AGENT-READY PRODUCTION HUB</div><h1>Make something<br /><span>worth watching.</span></h1><p>Bring Blender scenes from Codex or Claude into one place to review, revise, and retrieve finished videos.</p><div className="hero-action-row"><button className="primary-button hero-button" onClick={onCreate}><Icon name="plus" size={17} /> New production project <Icon name="arrow" size={16} /></button></div><div className="hero-assurance"><span className="status-dot" /> YOUR WORK STAYS YOURS <span className="assurance-divider">/</span> NO CLOUD UPLOADS</div></div>
      <div className="hero-art" aria-hidden="true"><div className="hero-orbit orbit-one" /><div className="hero-orbit orbit-two" /><div className="hero-orbit orbit-three" /><div className="hero-sun" /><div className="hero-film-card card-back"><span>SCENE 04</span><div className="card-landscape"><i /><b /><em /></div></div><div className="hero-film-card card-front"><span>RAYVIDZ / 001</span><div className="card-landscape landscape-front"><i /><b /><em /></div><div className="card-caption"><span>THE LONG WAY</span><small>00:18 · STORYBOARD</small></div></div><span className="hero-star star-one">✳</span><span className="hero-star star-two">✦</span><span className="hero-ring-number">01 — 05</span></div>
      <div className="hero-bottom-label"><span>BUILT FOR THE</span><b>BIG IDEA</b><span className="hero-bottom-line" /></div>
    </div>
    <div className="hub-summary-grid">
      <div className="hub-summary-card"><small>PROJECTS</small><b>{overview?.project_count ?? projects.length}</b><span>In your production hub</span></div>
      <div className="hub-summary-card"><small>READY FOR REVIEW</small><b>{overview?.pending_review_count ?? 0}</b><span>Agent versions awaiting review</span></div>
      <div className="hub-summary-card"><small>ACTIVE JOBS</small><b>{overview?.active_job_count ?? 0}</b><span>Queued or rendering</span></div>
      <div className="hub-summary-card"><small>DATA FOLDER</small><b>{storageReport ? `${(storageReport.total_bytes / 1024 ** 3).toFixed(1)} GiB` : 'Scanning…'}</b><span>Read-only storage inventory</span></div>
    </div>
    <section className="dashboard-recent"><div className="dashboard-recent-head"><div><small>QUEUE ACTIVITY</small><b>Recent productions</b></div><button className="text-button" onClick={onOpenMonitor}>Open monitor <Icon name="arrow" size={14} /></button></div>{overview?.recent_jobs.length ? <div className="dashboard-recent-list">{overview.recent_jobs.slice(0, 3).map((job) => <button key={job.id} onClick={() => onOpen(job.project_id)}><span className={`recent-job-dot job-${job.status}`} /><span className="recent-job-copy"><b>{job.output_name || job.kind || 'Production job'}</b><small>{job.project_name} · {formatDate(job.created_at)}</small></span><span className={`job-status-text text-${job.status}`}>{job.status.toUpperCase()}</span></button>)}</div> : <p>No productions have been queued yet.</p>}</section>
    <div className="dashboard-section-head"><div><div className="eyebrow"><span className="eyebrow-line" /> THE EDIT BAY</div><h2>Your projects <span className="project-count">{projects.length.toString().padStart(2, '0')}</span></h2></div><button className="text-button" onClick={onCreate}>New project <Icon name="plus" size={16} /></button></div>
    {projects.length ? <div className="project-grid">{projects.map((item, index) => <button className="project-card" key={item.id} onClick={() => onOpen(item.id)}><div className={`project-cover cover-${index % 4}`}><span className="cover-code">RAYVIDZ <i>/</i> {String(index + 1).padStart(2, '0')}</span><div className="cover-motif"><span /><span /><span /></div><span className="cover-open"><Icon name="arrow" size={17} /></span><span className="cover-ratio">{item.aspect_ratio}</span></div><div className="project-card-info"><div><h3>{item.name || 'Untitled project'}</h3><p>{item.topic || 'A fresh idea, taking shape.'}</p></div><span className="project-card-date">{formatDate(item.updated_at)}</span></div></button>)}</div> : <div className="dashboard-empty"><div className="empty-orbit"><div className="empty-orbit-core"><Icon name="film" size={26} /></div><span /></div><div className="empty-copy"><h3>Your production workspace is ready.</h3><p>Create a project brief, upload Blender source and rendered versions, then review scenes and send feedback to your agent.</p></div><button className="secondary-button" onClick={onCreate}>Create a production project <Icon name="arrow" size={15} /></button></div>}
    <div className="hub-shortcuts"><button onClick={onOpenLibrary}><Icon name="image" size={16} /><span><b>Asset library</b><small>Find source files and media by project</small></span><Icon name="arrow" size={15} /></button><button onClick={onOpenMonitor}><Icon name="clock" size={16} /><span><b>Production monitor</b><small>{overview?.active_job_count ?? 0} active jobs · latest job states</small></span><Icon name="arrow" size={15} /></button><button onClick={onOpenStorage}><Icon name="download" size={16} /><span><b>Storage &amp; exports</b><small>Usage breakdown, dry-run cleanup, finished videos</small></span><Icon name="arrow" size={15} /></button></div>
    <footer className="dashboard-footer"><span>RAYVIDZ <b>LOCAL VIDEO STUDIO</b></span><span>MAKE IT YOURS, FRAME BY FRAME.</span></footer>
  </section>
}

function AssetLibraryView({ assets, projects, query, mediaType, projectId, targetProjectId, loading, onQuery, onMediaType, onProjectId, onTargetProjectId, onReferenceAsset, onOpenProject }: { assets: Array<Asset & { project_name: string }>; projects: Project[]; query: string; mediaType: string; projectId: string; targetProjectId: string; loading: boolean; onQuery: (value: string) => void; onMediaType: (value: string) => void; onProjectId: (value: string) => void; onTargetProjectId: (value: string) => void; onReferenceAsset: (assetId: string) => void; onOpenProject: (id: string) => void }) {
  const [activeView, setActiveView] = useState<'models' | 'files'>('models')
  const [selectedModel, setSelectedModel] = useState<(Asset & { project_name: string }) | null>(null)
  const dialogRef = useRef<HTMLElement | null>(null)
  const returnFocusRef = useRef<HTMLElement | null>(null)
  const modelAssets = assets.filter((asset) => asset.original_name.toLowerCase().endsWith('.glb'))
  const fileAssets = assets.filter((asset) => !asset.original_name.toLowerCase().endsWith('.py'))
  const visibleAssets = activeView === 'models' ? modelAssets : fileAssets

  useEffect(() => {
    if (!selectedModel) return
    const dialog = dialogRef.current
    dialog?.focus()
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        closeModelPreview()
        return
      }
      if (event.key !== 'Tab' || !dialog) return
      const focusable = dialog.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], canvas[tabindex="0"]')
      if (!focusable.length) {
        event.preventDefault()
        dialog.focus()
        return
      }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog)) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [selectedModel])

  const openModelPreview = (asset: Asset & { project_name: string }) => {
    const activeElement = document.activeElement
    returnFocusRef.current = activeElement instanceof HTMLElement ? activeElement : null
    setSelectedModel(asset)
  }

  const closeModelPreview = () => {
    const returnFocus = returnFocusRef.current
    returnFocusRef.current = null
    setSelectedModel(null)
    window.requestAnimationFrame(() => returnFocus?.focus())
  }

  return <section className="hub-page">
    <div className="hub-page-heading"><div><div className="eyebrow"><span className="eyebrow-line" /> CROSS-PROJECT SEARCH</div><h1>Asset library</h1><p>Preview reusable 3D characters. Project scripts stay out of the library list.</p></div><label className="library-search"><Icon name="image" size={16} /><input value={query} onChange={(event) => onQuery(event.target.value)} placeholder="Search filename, project, or tag" aria-label="Search asset library" /></label></div>
    <div className="library-mode-tabs" role="tablist" aria-label="Asset library view">
      <button role="tab" aria-selected={activeView === 'models'} className={activeView === 'models' ? 'library-mode-active' : ''} onClick={() => setActiveView('models')}>3D characters <span>{modelAssets.length}</span></button>
      <button role="tab" aria-selected={activeView === 'files'} className={activeView === 'files' ? 'library-mode-active' : ''} onClick={() => setActiveView('files')}>Project files <span>{fileAssets.length}</span></button>
    </div>
    <div className="library-filter-row"><label>File type<select value={mediaType} onChange={(event) => onMediaType(event.target.value)}><option value="">All types</option><option value="source">3D models &amp; source packages</option><option value="video">Videos</option><option value="image">Images</option><option value="audio">Audio</option></select></label><label>Browse project<select value={projectId} onChange={(event) => onProjectId(event.target.value)}><option value="">All projects</option>{projects.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label>Link reusable file to<select value={targetProjectId} onChange={(event) => onTargetProjectId(event.target.value)}><option value="">Choose a project</option>{projects.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label></div>
    {loading && !assets.length ? <div className="asset-empty-note">Searching project assets…</div> : visibleAssets.length ? activeView === 'models' ? <div className="library-model-grid">{modelAssets.map((asset) => <article className="library-model-card" key={asset.id}>
      <div className="library-model-preview"><span>INTERACTIVE 3D</span><GLBModelViewer url={asset.url} name={asset.original_name} compact /></div>
      <div className="library-model-copy"><b title={asset.original_name}>{asset.original_name.replace(/\.glb$/i, '')}</b><span>{asset.project_name} · {formatBytes(asset.size_bytes)}{asset.shared ? ' · SHARED' : ''}</span><small>{asset.created_at ? formatDate(asset.created_at) : 'Date unavailable'}</small></div>
      <div className="library-model-actions"><button className="small-secondary" onClick={() => openModelPreview(asset)}>View 3D character</button><button className="asset-download" onClick={() => onOpenProject(asset.browse_project_id || asset.project_id)} aria-label="Open model project" title="Open project"><Icon name="arrow" size={14} /></button><a className="asset-download" href={asset.url} download={asset.original_name} aria-label="Download 3D model" title="Download model"><Icon name="download" size={14} /></a></div>
    </article>)}</div> : <div className="library-list">{fileAssets.map((asset) => <article className="library-item" key={asset.id}>
      <div className={`library-thumb asset-${asset.media_type}`}>{asset.media_type === 'image' ? <img src={asset.url} alt="" /> : <Icon name={asset.media_type === 'audio' ? 'audio' : asset.media_type === 'source' ? 'layers' : 'film'} size={20} />}</div>
      <div className="library-item-copy"><b title={asset.original_name}>{asset.original_name}</b><span>{asset.project_name} · {asset.media_type.toUpperCase()} · {formatBytes(asset.size_bytes)}{asset.shared ? ' · SHARED' : ''}</span><small>{asset.created_at ? formatDate(asset.created_at) : 'Date unavailable'}{asset.tags?.length ? ` · Tags: ${asset.tags.join(', ')}` : ''}</small></div>
      <button className="small-secondary" onClick={() => onOpenProject(asset.browse_project_id || asset.project_id)}>Open project</button><button className="small-secondary" disabled={!targetProjectId || targetProjectId === asset.project_id} onClick={() => onReferenceAsset(asset.id)}>Link file</button><a className="asset-download" href={asset.url} download={asset.original_name} aria-label={`Download ${asset.original_name}`}><Icon name="download" size={14} /></a>
    </article>)}</div> : <div className="hub-empty">{activeView === 'models' ? 'No GLB character models found. Upload a .glb model to preview it here.' : 'No matching project files found.'}</div>}
    {selectedModel && <div className="model-preview-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) closeModelPreview() }}>
      <section ref={dialogRef} className="model-preview-dialog" role="dialog" aria-modal="true" aria-labelledby="model-preview-title" tabIndex={-1}>
        <header><div><span className="eyebrow"><span className="eyebrow-line" /> 3D CHARACTER PREVIEW</span><h2 id="model-preview-title">{selectedModel.original_name.replace(/\.glb$/i, '')}</h2><p>{selectedModel.project_name} · drag the model to rotate</p></div><button className="scene-tool" onClick={closeModelPreview} aria-label="Close 3D preview"><Icon name="close" size={16} /></button></header>
        <GLBModelViewer url={selectedModel.url} name={selectedModel.original_name} />
      </section>
    </div>}
  </section>
}

function ProductionMonitorView({ overview, onOpenProject }: { overview: HubOverview | null; onOpenProject: (id: string) => void }) {
  const jobs = overview?.recent_jobs || []
  return <section className="hub-page">
    <div className="hub-page-heading"><div><div className="eyebrow"><span className="eyebrow-line" /> QUEUE AND WORKER ACTIVITY</div><h1>Production monitor</h1><p>Track render and export progress. Failures show the worker error currently saved on each job.</p></div><div className="monitor-count"><b>{overview?.active_job_count ?? 0}</b><span>active jobs</span></div></div>
    <div className="monitor-summary-row"><span>Queued <b>{overview?.job_counts.queued ?? 0}</b></span><span>Running <b>{overview?.job_counts.running ?? 0}</b></span><span>Completed <b>{overview?.job_counts.completed ?? 0}</b></span><span>Failed <b>{overview?.job_counts.failed ?? 0}</b></span></div>
    {jobs.length ? <div className="monitor-job-list">{jobs.map((job) => {
      const active = job.status === 'queued' || job.status === 'running'
      const percent = job.status === 'queued' ? 0 : Math.max(0, Math.min(100, job.progress))
      return <article className="monitor-job" key={job.id}><div className={`job-status-icon job-${job.status}`}>{job.status === 'completed' ? <Icon name="check" size={13} /> : job.status === 'failed' ? <Icon name="close" size={13} /> : <Icon name="clock" size={13} />}</div><div className="monitor-job-copy"><div className="monitor-job-head"><div><b>{job.output_name || job.kind || 'Production job'}</b><small>{job.project_name} · {formatDate(job.created_at)}</small></div><span className={`job-status-text text-${job.status}`}>{job.status.replaceAll('_', ' ').toUpperCase()}</span></div><p>{job.error || job.message}</p>{active && <div className="job-progress" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${percent}%` }} /></div>}</div>{job.download_url && <a className="asset-download" href={job.download_url} download aria-label="Download completed output"><Icon name="download" size={14} /></a>}<button className="small-secondary" onClick={() => onOpenProject(job.project_id)}>Open project</button></article>
    })}</div> : <div className="hub-empty">No production jobs have been queued yet.</div>}
  </section>
}

function StorageExportsView({ report, jobs, selected, selectedBytes, onToggle, onRefresh, onOpenProject }: { report: StorageReport | null; jobs: Array<Job & { project_name: string }>; selected: string[]; selectedBytes: number; onToggle: (jobId: string) => void; onRefresh: () => void; onOpenProject: (id: string) => void }) {
  const completedExports = jobs.filter((job) => job.status === 'completed' && job.download_url).slice(0, 40)
  return <section className="hub-page storage-page">
    <div className="hub-page-heading"><div><div className="eyebrow"><span className="eyebrow-line" /> READ-ONLY INVENTORY</div><h1>Storage &amp; exports</h1><p>Review disk use and a dependency-checked cleanup dry run. The current build does not delete files.</p></div><button className="small-secondary" onClick={onRefresh}><Icon name="clock" size={14} /> Refresh inventory</button></div>
    <section className="panel storage-card finished-exports"><h2>Finished video downloads</h2>{completedExports.length ? completedExports.map((job) => <div className="storage-project-row" key={job.id}><span>{job.output_name || job.kind}<small>{job.project_name} · {formatDate(job.created_at)}</small></span><div><a className="small-secondary" href={job.download_url || undefined} download>{'Download MP4'}</a><button className="small-secondary" onClick={() => onOpenProject(job.project_id)}>Open project</button></div></div>) : <p>Completed export downloads appear here.</p>}</section>
    {!report ? <div className="asset-empty-note">Scanning the data folder…</div> : <>
      <div className="storage-total"><div><small>DATA FOLDER</small><b>{formatStorageSize(report.total_bytes)} <span>({(report.total_bytes / 1e9).toFixed(2)} GB)</span></b><p>{report.file_count.toLocaleString()} files inventoried</p></div><div><small>DRY-RUN SELECTION</small><b>{formatStorageSize(selectedBytes)}</b><p>{selected.length} job workspace{selected.length === 1 ? '' : 's'} selected · no files deleted</p></div></div>
      <div className="storage-columns"><section className="panel storage-card"><h2>Usage by category</h2>{report.categories.map((item) => <div className="storage-row" key={item.name}><span>{item.name}<small>{item.file_count.toLocaleString()} files</small></span><b>{formatStorageSize(item.bytes)}</b><div className="storage-bar"><i style={{ width: `${Math.max(1, Math.min(100, item.bytes / Math.max(1, report.total_bytes) * 100))}%` }} /></div></div>)}</section><section className="panel storage-card"><h2>Usage by project</h2>{report.projects.slice(0, 12).map((item) => <div className="storage-project-row" key={item.id}><span>{item.name}<small>{item.file_count.toLocaleString()} files</small></span><b>{formatStorageSize(item.bytes)}</b></div>)}{!report.projects.length && <p>No project files found.</p>}</section></div>
      <section className="panel storage-card storage-job-card"><h2>Usage by production job</h2>{report.jobs.filter((item) => item.bytes > 0).slice(0, 12).map((item) => <div className="storage-project-row" key={item.id}><span>{item.project_name} · {item.name}<small>{item.kind} · {item.status} · {item.file_count.toLocaleString()} files</small></span><b>{formatStorageSize(item.bytes)}</b></div>)}{!report.jobs.some((item) => item.bytes > 0) && <p>No files could be attributed to individual jobs.</p>}<p className="storage-footnote">Files outside a known job folder are counted under their project or storage category.</p></section>
      <section className="panel cleanup-card"><div className="panel-heading"><div><h2>Cleanup candidates · dry run</h2><p>Only terminal-job intermediates with a matching job record are listed. Source files, final exports, deliverables, and active jobs stay protected.</p></div><span className="storage-candidate-total">Up to {formatBytes(report.candidate_bytes)}</span></div>
        {report.cleanup_candidates.length ? report.cleanup_candidates.map((group) => <details className="cleanup-group" key={group.job_id}><summary><input type="checkbox" checked={selected.includes(group.job_id)} onChange={() => onToggle(group.job_id)} onClick={(event) => event.stopPropagation()} aria-label={`Select ${group.file_count} candidate files`} /><span><b>{group.project_name}</b><small>{group.job_status.toUpperCase()} · {group.file_count.toLocaleString()} files · {group.reason}</small></span><strong>{formatStorageSize(group.bytes)}</strong></summary><div className="cleanup-file-list">{group.files.map((file) => <div key={file.path}><code>{file.path}</code><span>{formatStorageSize(file.bytes)}</span></div>)}</div></details>) : <div className="asset-empty-note">No validated temporary candidates were found. No data was changed.</div>}
        <div className="cleanup-dry-run-note"><Icon name="check" size={14} /> Analysis only. File deletion is not enabled.</div>
      </section>
      <section className="panel storage-card"><h2>Exact duplicate asset matches</h2>{report.duplicate_assets.length ? report.duplicate_assets.map((group) => <div className="duplicate-group" key={group.paths.join('|')}><b>{formatStorageSize(group.possible_duplicate_bytes)} possible duplicate storage</b>{group.paths.map((path) => <code key={path}>{path}</code>)}</div>) : <p>No byte-identical uploaded assets were found.</p>}</section>
    </>}
  </section>
}

function SceneCard({ scene, index, total, assets, selected, onSelect, onChange, onSave, onMove, onRemove }: { scene: Scene; index: number; total: number; assets: Asset[]; selected: boolean; onSelect: () => void; onChange: (patch: Partial<Scene>) => void; onSave: (scene: Scene) => void; onMove: (direction: -1 | 1) => void; onRemove: () => void }) {
  const asset = assets.find((item) => item.id === scene.asset_id)
  const save = () => onSave(scene)
  return <article className={`scene-card ${selected ? 'scene-selected' : ''}`} onClick={onSelect}>
    <div className="scene-index-col"><span className="scene-index">{String(index + 1).padStart(2, '0')}</span><span className="scene-connector" /></div>
    <div className="scene-card-content">
      <div className="scene-topline"><input className="scene-title-input" aria-label={`Scene ${index + 1} title`} value={scene.title} onChange={(event) => onChange({ title: event.target.value })} onBlur={save} /><div className="scene-tools"><span className="duration-label"><Icon name="clock" size={12} /><input aria-label={`Scene ${index + 1} duration in seconds`} type="number" min="1" max="60" step="0.5" value={scene.duration} onChange={(event) => onChange({ duration: Number(event.target.value) })} onBlur={save} /><span>s</span></span><button className="scene-tool" onClick={(event) => { event.stopPropagation(); onMove(-1) }} disabled={index === 0} aria-label="Move scene up"><Icon name="chevUp" size={14} /></button><button className="scene-tool" onClick={(event) => { event.stopPropagation(); onMove(1) }} disabled={index === total - 1} aria-label="Move scene down"><Icon name="chevDown" size={14} /></button><button className="scene-tool scene-delete" onClick={(event) => { event.stopPropagation(); onRemove() }} aria-label="Delete scene"><Icon name="trash" size={14} /></button></div></div>
      <div className="scene-body-row"><button type="button" className={`scene-thumb ${!asset ? 'scene-thumb-empty' : ''}`} onClick={(event) => { event.stopPropagation(); onSelect() }} aria-label="Select scene media">{asset?.media_type === 'image' ? <img src={asset.url} alt="" /> : asset?.media_type === 'video' ? <video muted src={asset.url} /> : <Icon name="image" size={17} />}{asset?.media_type === 'video' && <span className="thumb-play"><Icon name="play" size={11} /></span>}</button><div className="scene-fields"><select className="scene-asset-select" aria-label="Scene visual" value={scene.asset_id || ''} onChange={(event) => { onChange({ asset_id: event.target.value || null }); onSave({ ...scene, asset_id: event.target.value || null }) }}><option value="">Choose a visual from your media…</option>{assets.map((item) => <option key={item.id} value={item.id}>{item.media_type === 'video' ? '▶ ' : '▧ '}{item.original_name}</option>)}</select><textarea aria-label={`Scene ${index + 1} narration and subtitle`} className="scene-narration" placeholder="Narration or subtitle for this moment…" value={scene.narration} onChange={(event) => onChange({ narration: event.target.value })} onBlur={save} /></div></div>
    </div>
  </article>
}

function AssetRow({ asset, onPreview, onUnlinkShared }: { asset: Asset; onPreview: () => void; onUnlinkShared?: () => void }) {
  const canPreview = asset.media_type === 'image' || asset.media_type === 'video'
  return <div className="asset-row">
    <button className="asset-open" onClick={onPreview} disabled={!canPreview} aria-label={canPreview ? `Review ${asset.original_name}` : `Preview unavailable for ${asset.original_name}`}>
      <span className={`asset-thumb asset-${asset.media_type}`}>{asset.media_type === 'image' ? <img src={asset.url} alt="" /> : <Icon name={asset.media_type === 'audio' ? 'audio' : asset.media_type === 'source' ? 'layers' : 'film'} size={16} />}</span>
      <span className="asset-row-copy"><b title={asset.original_name}>{asset.original_name}</b><small>{asset.media_type.toUpperCase()} <span>·</span> {formatBytes(asset.size_bytes)}{asset.created_at ? ` · ${formatDate(asset.created_at)}` : ''}{asset.shared ? ' · SHARED' : ''}</small></span>
    </button>
    <a className="asset-download" href={asset.url} download={asset.original_name} aria-label={`Download ${asset.original_name}`} title="Download file"><Icon name="download" size={14} /></a>
    {asset.shared && onUnlinkShared && <button className="asset-unlink-button" onClick={onUnlinkShared}>Unlink</button>}
  </div>
}

function JobsPanel({ jobs, onCancel }: { jobs: Job[]; onCancel: (job: Job) => void }) {
  if (!jobs.length) return <section className="jobs-card"><div className="jobs-empty-icon"><Icon name="clock" size={17} /></div><span><b>Exports appear here</b><small>Queue a video when your storyboard is ready.</small></span></section>
  return (
    <section className="panel jobs-panel">
      <div className="jobs-head"><div><h2>Export queue</h2><p>Jobs keep running while you work.</p></div><span className="queue-count">{jobs.length.toString().padStart(2, '0')}</span></div>
      <div className="job-list">
        {jobs.slice(0, 3).map((job) => {
          const active = job.status === 'running' || job.status === 'queued'
          const percent = job.status === 'queued' ? 0 : Math.max(0, Math.min(100, job.progress))
          return (
            <div className="job-item" key={job.id}>
              <div className={`job-status-icon job-${job.status}`}>{job.status === 'completed' ? <Icon name="check" size={13} /> : job.status === 'failed' ? <Icon name="close" size={13} /> : <Icon name="clock" size={13} />}</div>
              <div className="job-copy">
                <div className="job-title-row"><b>{job.output_name || (job.kind === 'lyrics_video' ? 'Lyrics video' : job.kind === 'production_render' ? '3D production render' : job.kind === 'comfy_image' ? 'Generated image' : 'Video export')}</b><span className={`job-status-text text-${job.status}`}>{job.status.toUpperCase()}</span></div>
                {active ? (
                  <>
                    <div className="job-progress-meta"><span>{job.status === 'queued' ? 'Waiting for render to start' : job.message}</span><b>{percent}%</b></div>
                    <div className="job-progress" role="progressbar" aria-label={`${job.kind === 'lyrics_video' ? 'Lyrics video' : 'Video'} render progress`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-valuetext={`${percent}% — ${job.status === 'queued' ? 'queued' : job.message}`}><i style={{ width: `${percent}%` }} /></div>
                  </>
                ) : <div className="job-message">{job.error || job.message}</div>}
              </div>
              {job.status === 'completed' && job.download_url ? (
                <>
                  <a className="job-download" href={job.download_url} download aria-label={job.kind === 'comfy_image' ? 'Download generated image' : 'Download MP4 export'} title={job.kind === 'comfy_image' ? 'Download image' : 'Download MP4'}><Icon name="download" size={15} /></a>
                  {job.kind === 'lyrics_video' && job.captions_url && <a className="job-caption-download" href={job.captions_url} download aria-label="Download lyric captions" title="Download SRT captions">SRT</a>}
                </>
              ) : active ? <button className="job-download" onClick={() => onCancel(job)} aria-label="Cancel export"><Icon name="close" size={15} /></button> : null}
            </div>
          )
        })}
      </div>
    </section>
  )
}

export default App
