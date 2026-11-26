import { useEffect, useMemo, useRef, useState } from 'react'
import { api, formatBytes, type Asset, type SubtitleCue, type SubtitleDraft, type SubtitleTranscriptionResult } from './api'

type Props = {
  projectId: string
  projectName: string
  assets: Asset[]
  onClose: () => void
  onTranscribe: (file: File | null, assetId: string | null, language: string, signal: AbortSignal, onSourceSaved: (assetId: string) => void) => Promise<SubtitleTranscriptionResult>
}

function parseSrtTime(value: string): number {
  const parts = value.replace(',', '.').split(':').map(Number)
  if (parts.length !== 3 || parts.some((part) => !Number.isFinite(part))) return 0
  return parts[0] * 3600 + parts[1] * 60 + parts[2]
}

function formatSrtTime(seconds: number): string {
  const milliseconds = Math.max(0, Math.round(seconds * 1000))
  const hours = Math.floor(milliseconds / 3600000)
  const minutes = Math.floor((milliseconds % 3600000) / 60000)
  const secs = Math.floor((milliseconds % 60000) / 1000)
  const fraction = milliseconds % 1000
  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(secs).padStart(2, '0')},${String(fraction).padStart(3, '0')}`
}

function readSrt(text: string): SubtitleCue[] {
  return text.replace(/\r/g, '').split(/\n\s*\n/).flatMap((block) => {
    const lines = block.trim().split('\n')
    const timeIndex = lines.findIndex((line) => line.includes('-->'))
    if (timeIndex < 0) return []
    const timing = lines[timeIndex].match(/(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,.]\d{3})/)
    if (!timing) return []
    const start = parseSrtTime(timing[1])
    const end = parseSrtTime(timing[2])
    const value = lines.slice(timeIndex + 1).join('\n').trim()
    return value && end > start ? [{ text: value, start, end, confidence: 1 }] : []
  })
}

function showTime(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const remainder = (seconds % 60).toFixed(1).padStart(4, '0')
  return `${String(minutes).padStart(2, '0')}:${remainder}`
}

function safeFileName(value: string): string {
  return value.replace(/[^a-z0-9._-]+/gi, '-').replace(/^-+|-+$/g, '') || 'rayvidz-subtitles'
}

export function SubtitleEditor({ projectId, projectName, assets, onClose, onTranscribe }: Props) {
  const [sourceFile, setSourceFile] = useState<File | null>(null)
  const [sourceAssetId, setSourceAssetId] = useState('')
  const [sourceUrl, setSourceUrl] = useState('')
  const [duration, setDuration] = useState(0)
  const [currentTime, setCurrentTime] = useState(0)
  const [language, setLanguage] = useState('')
  const [model, setModel] = useState('')
  const [cues, setCues] = useState<SubtitleCue[]>([])
  const [transcribing, setTranscribing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(true)
  const [draftLoaded, setDraftLoaded] = useState(false)
  const [problem, setProblem] = useState('')
  const [notice, setNotice] = useState('')
  const sourceInput = useRef<HTMLInputElement>(null)
  const srtInput = useRef<HTMLInputElement>(null)
  const player = useRef<HTMLVideoElement | HTMLAudioElement>(null)
  const transcriptionAbort = useRef<AbortController | null>(null)
  const transcriptionRevision = useRef(0)
  const sourceAsset = assets.find((asset) => asset.id === sourceAssetId)
  const isVideo = sourceFile?.type.startsWith('video/') || sourceAsset?.media_type === 'video'

  const timingsValid = useMemo(() => cues.every((cue, index) => (
    cue.text.trim() && cue.start >= 0 && cue.end > cue.start && (!duration || cue.end <= duration + 0.05)
      && (index === 0 || cue.start >= cues[index - 1].end - 0.001)
  )), [cues, duration])

  useEffect(() => {
    let cancelled = false
    api<{ draft: SubtitleDraft | null }>(`/projects/${projectId}/subtitle-draft`).then(({ draft }) => {
      if (cancelled || !draft) return
      setSourceAssetId(draft.source_asset_id || '')
      setLanguage(draft.language || '')
      setCues(draft.cues || [])
      setNotice(`Loaded the saved subtitle draft${draft.updated_at ? ` from ${new Date(draft.updated_at).toLocaleString()}` : ''}.`)
    }).catch((error) => {
      if (!cancelled) setProblem((error as Error).message)
    }).finally(() => {
      if (!cancelled) setDraftLoaded(true)
    })
    return () => { cancelled = true }
  }, [projectId])

  useEffect(() => {
    if (!sourceFile) { setSourceUrl(sourceAsset?.url || ''); return }
    const url = URL.createObjectURL(sourceFile)
    setSourceUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [sourceFile, sourceAsset?.url])

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !saving) closeEditor()
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [saving, onClose])

  const closeEditor = () => {
    transcriptionAbort.current?.abort()
    transcriptionAbort.current = null
    onClose()
  }

  const selectNewSource = (file?: File) => {
    if (!file) return
    transcriptionAbort.current?.abort()
    setSourceFile(file)
    setSourceAssetId('')
    setDuration(0)
    setCurrentTime(0)
    setCues([])
    setLanguage('')
    setSaved(false)
    setModel('')
    setProblem('')
    setNotice(`${file.name} selected. Transcribe the track or import an SRT.`)
  }

  const selectAsset = (assetId: string) => {
    transcriptionAbort.current?.abort()
    setSourceAssetId(assetId)
    setSourceFile(null)
    setDuration(0)
    setCurrentTime(0)
    setCues([])
    setLanguage('')
    setSaved(false)
    setModel('')
    setProblem('')
    setNotice('Track selected. Transcribe speech or import an SRT file.')
  }

  const transcribe = async () => {
    if (!sourceFile && !sourceAsset) { setProblem('Choose an audio or video track first.'); return }
    transcriptionRevision.current += 1
    const revision = transcriptionRevision.current
    const controller = new AbortController()
    transcriptionAbort.current?.abort()
    transcriptionAbort.current = controller
    setTranscribing(true)
    setProblem('')
    setNotice('')
    try {
      const result = await onTranscribe(sourceFile, sourceAssetId || null, language.trim(), controller.signal, (assetId) => {
        setSourceAssetId(assetId)
        setSourceFile(null)
      })
      if (revision !== transcriptionRevision.current) return
      setCues(result.cues)
      setDuration(result.duration)
      setLanguage(result.language)
      setModel(result.model)
      setSaved(false)
      setNotice(`${result.cues.length} draft cues created in ${result.language.toUpperCase()} with ${result.model}. Review the text and timing, then save the draft or download the SRT.`)
    } catch (error) {
      if ((error as Error).name !== 'AbortError') setProblem((error as Error).message)
    } finally {
      if (transcriptionAbort.current === controller) transcriptionAbort.current = null
      setTranscribing(false)
    }
  }

  const importSrt = async (file?: File) => {
    if (!file) return
    const imported = readSrt(await file.text())
    if (!imported.length) { setProblem('No valid SRT cues were found in that file.'); return }
    setCues(imported)
    setSaved(false)
    setProblem('')
    setNotice(`${imported.length} subtitle cues imported. Review them and save the draft.`)
  }

  const editCue = (index: number, patch: Partial<SubtitleCue>) => {
    setCues((items) => items.map((cue, cueIndex) => cueIndex === index ? { ...cue, ...patch } : cue))
    setSaved(false)
    setProblem('')
  }

  const removeCue = (index: number) => {
    setCues((items) => items.filter((_, cueIndex) => cueIndex !== index))
    setSaved(false)
  }

  const addCue = () => {
    const start = Number(Math.min(currentTime, Math.max(0, duration - 0.4)).toFixed(2))
    const end = Number(Math.min(duration || currentTime + 2, Math.max(start + 0.4, currentTime + 2)).toFixed(2))
    const next = [...cues, { text: '', start, end, confidence: 1 }].sort((a, b) => a.start - b.start)
    setCues(next)
    setSaved(false)
  }

  const saveDraft = async () => {
    if (!timingsValid) { setProblem('Fill every cue and make sure timings are ordered, non-overlapping, and inside the track.'); return }
    setSaving(true)
    setProblem('')
    try {
      const response = await api<{ saved: boolean; updated_at: string }>(`/projects/${projectId}/subtitle-draft`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source_asset_id: sourceAssetId || null, language, cues }),
      })
      setSaved(response.saved)
      setNotice('Subtitle draft saved to this project.')
    } catch (error) {
      setProblem((error as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const downloadSrt = () => {
    if (!timingsValid) { setProblem('Fill every cue and fix timing overlaps before downloading SRT.'); return }
    const body = cues.map((cue, index) => `${index + 1}\n${formatSrtTime(cue.start)} --> ${formatSrtTime(cue.end)}\n${cue.text.trim()}\n`).join('\n')
    const blob = new Blob([`\uFEFF${body}`], { type: 'application/x-subrip;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${safeFileName(projectName)}-subtitles.srt`
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    setNotice('SRT downloaded with the reviewed cue text and timings.')
  }

  return <div className="lyrics-editor-overlay subtitle-editor-overlay" role="dialog" aria-modal="true" aria-labelledby="subtitle-editor-title">
    <header className="lyrics-editor-topbar">
      <button className="icon-button lyrics-back" onClick={closeEditor} disabled={saving} aria-label="Close subtitle editor">‹</button>
      <div className="lyrics-editor-heading"><span className="eyebrow"><span className="eyebrow-line" /> PROJECT SUBTITLES</span><h1 id="subtitle-editor-title">Subtitle editor</h1><p>Transcribe speech locally, review each cue, and save or download SRT captions.</p></div>
      <div className="subtitle-top-actions">
        <button className="small-secondary" onClick={() => void saveDraft()} disabled={saving || transcribing || saved || !timingsValid}>{saving ? 'Saving…' : 'Save draft'}</button>
        <button className="primary-button lyrics-export-button" onClick={downloadSrt} disabled={!cues.length || !timingsValid || transcribing}>Download SRT</button>
      </div>
    </header>

    <div className="subtitle-editor-layout">
      <aside className="subtitle-source-column">
        <section className="panel lyrics-setup-card">
          <div className="lyrics-step-heading"><span>01</span><div><h2>Choose a source</h2><p>Use a video with speech or an audio track.</p></div></div>
          <input ref={sourceInput} className="visually-hidden" type="file" accept="audio/*,video/mp4,.mp3,.mp4,.m4a,.wav,.aac,.flac,.ogg" onChange={(event) => { selectNewSource(event.target.files?.[0]); event.target.value = '' }} />
          <button className={`lyrics-file-drop ${sourceFile || sourceAsset ? 'lyrics-file-ready' : ''}`} onClick={() => sourceInput.current?.click()}><span className="lyrics-file-icon">♫</span><span><b>{sourceFile?.name || sourceAsset?.original_name || 'Select audio or video'}</b><small>{sourceFile ? `${formatBytes(sourceFile.size)} · ${duration ? `${showTime(duration)} long` : 'Read track length from player'}` : sourceAsset ? `${sourceAsset.media_type.toUpperCase()} · ${duration ? `${showTime(duration)} long` : 'Project asset'}` : 'Transcription runs on this computer'}</small></span><span className="lyrics-file-action">{sourceFile || sourceAsset ? 'CHANGE' : 'BROWSE'}</span></button>
          {assets.some((asset) => asset.media_type === 'audio' || asset.media_type === 'video') && <select className="lyrics-existing-asset" value={sourceAssetId} aria-label="Use a saved audio or video asset" onChange={(event) => selectAsset(event.target.value)}><option value="">Choose an existing asset…</option>{assets.filter((asset) => asset.media_type === 'audio' || asset.media_type === 'video').map((asset) => <option key={asset.id} value={asset.id}>{asset.media_type.toUpperCase()} · {asset.original_name}</option>)}</select>}
          <div className="subtitle-player">{sourceUrl && (isVideo ? <video ref={(element) => { player.current = element }} controls preload="metadata" src={sourceUrl} onLoadedMetadata={(event) => { const length = event.currentTarget.duration; if (Number.isFinite(length)) setDuration(length) }} onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)} /> : <audio ref={(element) => { player.current = element }} controls preload="metadata" src={sourceUrl} onLoadedMetadata={(event) => { const length = event.currentTarget.duration; if (Number.isFinite(length)) setDuration(length) }} onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)} />)}</div>
          <label className="subtitle-language-field"><span>LANGUAGE</span><input value={language} onChange={(event) => { setLanguage(event.target.value); setSaved(false) }} maxLength={16} placeholder="Auto-detect (or enter tl, en, etc.)" /></label>
          <button className="primary-button subtitle-transcribe-button" onClick={() => void transcribe()} disabled={transcribing || (!sourceFile && !sourceAsset)}>{transcribing ? 'Transcribing…' : 'Transcribe speech locally'}</button>
          <p className="subtitle-local-note">Transcription runs on this RayVidz server using Whisper small on CPU. First use downloads the model once. Long tracks can take a few minutes.</p>
          {model && <span className="subtitle-model-tag">LAST TRANSCRIPT · {model} · {language.toUpperCase()}</span>}
        </section>

        <section className="panel lyrics-setup-card">
          <div className="lyrics-step-heading"><span>02</span><div><h2>Import subtitles</h2><p>Load an existing SRT and refine it here.</p></div></div>
          <input ref={srtInput} className="visually-hidden" type="file" accept=".srt,application/x-subrip,text/plain" onChange={(event) => { void importSrt(event.target.files?.[0]); event.target.value = '' }} />
          <button className="small-secondary" onClick={() => srtInput.current?.click()}>Import .SRT file</button>
        </section>
      </aside>

      <main className="subtitle-review-column">
        <section className="panel subtitle-review-panel">
          <div className="subtitle-review-heading"><div><span className="eyebrow">CUE REVIEW</span><h2>{cues.length ? `${cues.length} subtitle cues` : 'Your transcript will appear here'}</h2><p>{draftLoaded && saved ? 'Saved in this project' : 'Review low-confidence cues and correct any wording before saving.'}</p></div><button className="small-secondary" onClick={addCue} disabled={!duration}>Add at playhead</button></div>
          {notice && <div className="lyrics-notice">{notice}</div>}
          {problem && <div className="lyrics-problem" role="alert">{problem}</div>}
          {cues.length ? <div className="subtitle-cue-list">{cues.map((cue, index) => <article className={`subtitle-cue-card ${cue.confidence < 0.5 ? 'subtitle-low-confidence' : ''}`} key={index}>
            <div className="subtitle-cue-top"><span>CUE {String(index + 1).padStart(2, '0')}</span><span>{showTime(cue.start)} – {showTime(cue.end)}</span><span className="subtitle-confidence">{cue.confidence < 0.5 ? 'CHECK WORDING' : `${Math.round(cue.confidence * 100)}% confidence`}</span><button className="text-button" onClick={() => removeCue(index)} aria-label={`Remove cue ${index + 1}`}>Remove</button></div>
            <textarea aria-label={`Subtitle cue ${index + 1} text`} value={cue.text} maxLength={300} rows={2} onChange={(event) => editCue(index, { text: event.target.value })} />
            <div className="subtitle-timing-row"><label><span>IN · SEC</span><input type="number" min="0" max={duration || undefined} step="0.1" value={cue.start} onChange={(event) => editCue(index, { start: Number(event.target.value) })} /></label><button onClick={() => editCue(index, { start: Number(currentTime.toFixed(2)) })}>Set in · {showTime(currentTime)}</button><label><span>OUT · SEC</span><input type="number" min="0" max={duration || undefined} step="0.1" value={cue.end} onChange={(event) => editCue(index, { end: Number(event.target.value) })} /></label><button onClick={() => editCue(index, { end: Number(currentTime.toFixed(2)) })}>Set out</button><button onClick={() => { if (player.current) player.current.currentTime = cue.start }}>Play cue</button></div>
          </article>)}</div> : <div className="subtitle-empty-state"><span>01</span><p>Transcribe a track or import an SRT to start reviewing subtitles.</p></div>}
          {cues.length > 0 && !timingsValid && <div className="lyrics-problem" role="alert">Fill each subtitle and fix timing overlaps before saving or downloading.</div>}
          {cues.length > 0 && <div className="subtitle-review-footer"><span>{saved ? 'Draft saved' : 'Unsaved changes'}</span><button className="small-secondary" onClick={() => void saveDraft()} disabled={saving || transcribing || saved || !timingsValid}>{saving ? 'Saving…' : 'Save draft'}</button><button className="primary-button" onClick={downloadSrt} disabled={!timingsValid || transcribing}>Download SRT</button></div>}
        </section>
      </main>
    </div>
  </div>
}
