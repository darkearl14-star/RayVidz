import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, json, patchJson } from './api'

type LocalWorker = {
  device_name: string
  gpu_name: string
  vram_mb: number
  connected: boolean
  hub_url: string | null
  worker_id: string | null
  status: 'disconnected' | 'pending' | 'approved' | 'rejected' | 'revoked' | string
  available: boolean
  last_error: string | null
}

type HubDevice = {
  id: string
  name: string
  gpu_name: string
  vram_mb: number
  app_version: string
  status: 'pending' | 'approved' | 'rejected' | 'revoked' | string
  available: boolean
  sharing_enabled: boolean
  busy: boolean
  online: boolean
  last_seen: string | null
  created_at: string | null
}

const emptyLocal: LocalWorker = {
  device_name: 'This PC', gpu_name: 'Checking…', vram_mb: 0, connected: false,
  hub_url: null, worker_id: null, status: 'disconnected', available: false, last_error: null,
}

export function GpuSharingPanel({ onNotify }: { onNotify: (message: string) => void }) {
  const [local, setLocal] = useState<LocalWorker>(emptyLocal)
  const [devices, setDevices] = useState<HubDevice[]>([])
  const [hubUrl, setHubUrl] = useState('')
  const [inviteCode, setInviteCode] = useState('')
  const [accessClientId, setAccessClientId] = useState('')
  const [accessClientSecret, setAccessClientSecret] = useState('')
  const [workerName, setWorkerName] = useState('')
  const [invite, setInvite] = useState('')
  const [loading, setLoading] = useState(true)
  const [working, setWorking] = useState(false)
  const [decisionId, setDecisionId] = useState('')
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    const [localResult, devicesResult] = await Promise.allSettled([
      api<LocalWorker>('/workers/local'),
      api<{ devices: HubDevice[] }>('/workers/admin/devices'),
    ])
    if (localResult.status === 'fulfilled') {
      setLocal(localResult.value)
      setWorkerName((current) => current || localResult.value.device_name)
      setHubUrl((current) => current || localResult.value.hub_url || '')
    }
    if (devicesResult.status === 'fulfilled') setDevices(devicesResult.value.devices)
    else if (localResult.status === 'rejected') setError((localResult.reason as Error).message)
    setLoading(false)
  }, [])

  useEffect(() => {
    void refresh()
    const timer = window.setInterval(() => { void refresh() }, 5000)
    return () => window.clearInterval(timer)
  }, [refresh])

  const createInvite = async () => {
    setWorking(true)
    setError('')
    try {
      const result = await api<{ code: string }>('/workers/admin/invitations', { method: 'POST' })
      setInvite(result.code)
      await refresh()
      onNotify('One-time GPU worker invitation created')
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setWorking(false)
    }
  }

  const connectWorker = async (event: FormEvent) => {
    event.preventDefault()
    setWorking(true)
    setError('')
    try {
      await api('/workers/local/connect', json({
        hub_url: hubUrl, invitation_code: inviteCode, name: workerName,
        access_client_id: accessClientId, access_client_secret: accessClientSecret,
      }))
      setInviteCode('')
      setAccessClientId('')
      setAccessClientSecret('')
      await refresh()
      onNotify('GPU sharing request sent to the Hub')
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setWorking(false)
    }
  }

  const setAvailable = async (available: boolean) => {
    setWorking(true)
    setError('')
    try {
      await api('/workers/local/availability', patchJson({ available }))
      await refresh()
      onNotify(available ? 'This GPU is available for sharing' : 'GPU sharing paused')
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setWorking(false)
    }
  }

  const disconnectWorker = async () => {
    setWorking(true)
    setError('')
    try {
      await api('/workers/local/disconnect', { method: 'POST' })
      setLocal({ ...emptyLocal, device_name: local.device_name, gpu_name: local.gpu_name, vram_mb: local.vram_mb })
      onNotify('This PC disconnected from GPU sharing')
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setWorking(false)
    }
  }

  const decide = async (deviceId: string, decision: 'approve' | 'reject') => {
    setDecisionId(deviceId)
    setError('')
    try {
      await api(`/workers/admin/devices/${deviceId}/decision`, json({ decision }))
      await refresh()
      onNotify(decision === 'approve' ? 'GPU worker approved' : 'GPU worker request rejected')
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setDecisionId('')
    }
  }

  const revoke = async (deviceId: string) => {
    setDecisionId(deviceId)
    setError('')
    try {
      await api(`/workers/admin/devices/${deviceId}`, { method: 'DELETE' })
      await refresh()
      onNotify('GPU worker access revoked')
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setDecisionId('')
    }
  }

  const pending = devices.filter((device) => device.status === 'pending')
  const approved = devices.filter((device) => device.status === 'approved')

  return (
    <section className="gpu-sharing-page">
      <div className="gpu-sharing-intro">
        <div className="eyebrow"><span className="eyebrow-line" /> RAYVIDZ NETWORK</div>
        <h1>GPU sharing</h1>
        <p>Approve the computers you trust, then mark a worker’s GPU available to the Hub.</p>
      </div>

      {error && <div className="gpu-sharing-alert" role="alert">{error}</div>}

      <div className="gpu-sharing-grid">
        <section className="gpu-card gpu-local-card">
          <div className="gpu-card-head">
            <div><span className="gpu-card-kicker">THIS COMPUTER</span><h2>{local.device_name}</h2></div>
            <span className={`gpu-status-pill ${local.connected ? `gpu-${local.status}` : 'gpu-disconnected'}`}>
              {local.connected ? local.status : 'not connected'}
            </span>
          </div>
          <div className="gpu-hardware-box">
            <span className="gpu-hardware-mark" aria-hidden="true">GPU</span>
            <div><b>{local.gpu_name}</b><small>{local.vram_mb ? `${(local.vram_mb / 1024).toFixed(1)} GB VRAM` : 'Dedicated NVIDIA GPU required'}</small></div>
          </div>

          {!local.connected ? (
            <form className="gpu-connect-form" onSubmit={connectWorker}>
              <label>HUB ADDRESS<input type="url" required placeholder="https://rayvidz.yourdomain.com" value={hubUrl} onChange={(event) => setHubUrl(event.target.value)} /></label>
              <label>ONE-TIME INVITATION CODE<input required autoComplete="off" value={inviteCode} onChange={(event) => setInviteCode(event.target.value)} /></label>
              <label>WORKER NAME<input required maxLength={120} value={workerName} onChange={(event) => setWorkerName(event.target.value)} /></label>
              <details className="gpu-access-details"><summary>Cloudflare Access service token (optional)</summary><p>Fill this in if your Hub requires machine authentication at Cloudflare Access.</p><label>CLIENT ID<input autoComplete="off" value={accessClientId} onChange={(event) => setAccessClientId(event.target.value)} /></label><label>CLIENT SECRET<input type="password" autoComplete="new-password" value={accessClientSecret} onChange={(event) => setAccessClientSecret(event.target.value)} /></label></details>
              <button className="primary-button" disabled={working || loading || local.gpu_name === 'Checking…'}>{working ? 'Sending request…' : 'Request to share GPU'}</button>
            </form>
          ) : (
            <div className="gpu-local-controls">
              <div className="gpu-hub-address"><span>CONNECTED HUB</span><b>{local.hub_url}</b></div>
              {local.status === 'pending' && <div className="gpu-info-callout">Request sent. The Hub master admin must approve this computer before sharing can be enabled.</div>}
              {local.status === 'approved' && <label className={`gpu-share-toggle ${local.available ? 'is-on' : ''}`}>
                <span><b>Available for sharing GPU</b><small>{local.available ? 'The Hub sees this worker as ready.' : 'Keep this off when you need this computer’s GPU locally.'}</small></span>
                <input type="checkbox" checked={local.available} disabled={working} onChange={(event) => void setAvailable(event.target.checked)} aria-label="Available for sharing GPU" />
              </label>}
              {local.status === 'rejected' && <div className="gpu-info-callout gpu-callout-error">The Hub admin rejected this request. Disconnect and request a new invitation to try again.</div>}
              {local.last_error && <div className="gpu-info-callout gpu-callout-error">Hub connection issue: {local.last_error}</div>}
              <button className="gpu-link-button" disabled={working} onClick={() => void disconnectWorker()}>Disconnect this computer</button>
            </div>
          )}
          <p className="gpu-footnote">When this PC is approved and available, the Hub can send it queued 3D production renders. The Hub validates and stores the returned MP4.</p>
        </section>

        <section className="gpu-card gpu-admin-card">
          <div className="gpu-card-head">
            <div><span className="gpu-card-kicker">HUB MASTER ADMIN</span><h2>Worker approvals</h2></div>
            <span className="gpu-count-pill">{pending.length} pending</span>
          </div>
          <p className="gpu-admin-copy">Create a one-use invitation for a RayVidz computer. Its access stays pending until you approve it here.</p>
          <button className="small-secondary gpu-invite-button" disabled={working} onClick={() => void createInvite()}>{working ? 'Creating…' : 'Create worker invitation'}</button>
          {invite && <div className="gpu-invite-code"><span>ONE-TIME CODE · EXPIRES IN 30 MINUTES</span><code>{invite}</code><button onClick={() => { void navigator.clipboard.writeText(invite).then(() => onNotify('Invitation copied')) }}>Copy code</button></div>}

          <div className="gpu-device-list">
            <div className="gpu-list-heading"><b>REQUESTS</b><span>{pending.length}</span></div>
            {pending.length ? pending.map((device) => <div className="gpu-device-row" key={device.id}>
              <div className="gpu-device-info"><b>{device.name}</b><span>{device.gpu_name} · {device.vram_mb ? `${(device.vram_mb / 1024).toFixed(1)} GB VRAM` : 'VRAM unknown'}</span></div>
              <div className="gpu-device-actions"><button className="gpu-approve-button" disabled={decisionId === device.id} onClick={() => void decide(device.id, 'approve')}>Approve</button><button className="gpu-reject-button" disabled={decisionId === device.id} onClick={() => void decide(device.id, 'reject')}>Reject</button></div>
            </div>) : <div className="gpu-empty-state">No worker requests waiting for approval.</div>}
          </div>

          <div className="gpu-device-list">
            <div className="gpu-list-heading"><b>APPROVED WORKERS</b><span>{approved.length}</span></div>
            {approved.length ? approved.map((device) => <div className="gpu-device-row" key={device.id}>
              <div className="gpu-device-info"><b>{device.name}<span className={`gpu-online-dot ${device.online ? 'online' : ''}`} />{device.online ? <small>ONLINE</small> : <small>OFFLINE</small>}</b><span>{device.gpu_name} · {device.vram_mb ? `${(device.vram_mb / 1024).toFixed(1)} GB VRAM` : 'VRAM unknown'}</span></div>
              <div className="gpu-approved-state"><span className={device.busy || device.available ? 'available' : ''}>{device.busy ? 'RENDERING' : device.available ? 'AVAILABLE' : device.sharing_enabled ? 'WAITING' : 'PAUSED'}</span><button className="gpu-reject-button" disabled={decisionId === device.id} onClick={() => void revoke(device.id)}>Revoke</button></div>
            </div>) : <div className="gpu-empty-state">Approved workers will appear here.</div>}
          </div>
        </section>
      </div>
    </section>
  )
}
