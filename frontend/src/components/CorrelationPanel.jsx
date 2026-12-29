import { useEffect, useMemo, useState } from 'react'
import { GitMerge, LoaderCircle, Network, Play, ShieldQuestion } from 'lucide-react'
import { getCorrelationEvents, getCorrelationGroups, getCorrelationRelationships, runCorrelation } from '../api.js'
import './CorrelationPanel.css'

function formatTimestamp(value) {
  if (!value) return 'Timestamp unavailable'
  return `${new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' })} UTC`
}

function reasonLabel(reason) {
  return ({
    same_user_id: 'same user ID',
    same_ip_address: 'same IP address (user identity not inferred)',
    same_device_id: 'same device ID',
  })[reason] || reason
}

function eventReference(ref, events) {
  const event = events.find((item) => item.upload_id === ref.upload_id && item.row_number === ref.row_number)
  return event ? `${event.category} · ${event.filename} · row ${event.row_number}` : `${ref.upload_id} · row ${ref.row_number}`
}

export default function CorrelationPanel() {
  const [windowSeconds, setWindowSeconds] = useState(900)
  const [run, setRun] = useState(null)
  const [groups, setGroups] = useState([])
  const [selectedGroupId, setSelectedGroupId] = useState('')
  const [events, setEvents] = useState([])
  const [relationships, setRelationships] = useState([])
  const [busy, setBusy] = useState(false)
  const [loadingGroup, setLoadingGroup] = useState(false)
  const [error, setError] = useState('')

  async function refreshGroups(runId) {
    const result = await getCorrelationGroups(runId)
    setRun(result.run)
    setGroups(result.groups)
    const nextId = result.groups.some((group) => group.id === selectedGroupId)
      ? selectedGroupId : (result.groups[0]?.id || '')
    setSelectedGroupId(nextId)
    if (!nextId) { setEvents([]); setRelationships([]) }
  }

  useEffect(() => { refreshGroups().catch((err) => setError(err.message)) }, [])
  useEffect(() => {
    if (!selectedGroupId) return
    let active = true
    setLoadingGroup(true)
    Promise.all([getCorrelationEvents(selectedGroupId), getCorrelationRelationships(selectedGroupId)])
      .then(([eventData, relationshipData]) => {
        if (active) { setEvents(eventData.events); setRelationships(relationshipData.relationships) }
      })
      .catch((err) => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoadingGroup(false) })
    return () => { active = false }
  }, [selectedGroupId])

  async function handleRun() {
    setBusy(true)
    setError('')
    try {
      const result = await runCorrelation(Number(windowSeconds))
      await refreshGroups(result.run_id)
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }

  const relatedEvents = useMemo(() => groups.reduce((total, group) => total + group.event_count, 0), [groups])

  return <section className="panel correlation-panel">
    <div className="panel-heading correlation-heading">
      <div><div className="eyebrow">MODULE 4 · EXPLAINABLE LINKS</div><h2>Event correlation</h2><p>Connect cross-category events by matching identifiers inside a time window.</p></div>
      <div className="correlation-controls"><label>Window (seconds)<input aria-label="Correlation time window in seconds" type="number" min="1" max="86400" value={windowSeconds} onChange={(event) => setWindowSeconds(event.target.value)} /></label><button className="run-correlation-button" onClick={handleRun} disabled={busy || !windowSeconds || Number(windowSeconds) < 1 || Number(windowSeconds) > 86400}>{busy ? <LoaderCircle className="spin" size={14} /> : <Play size={13} />}Run correlation</button></div>
    </div>
    {error && <div className="correlation-error" role="alert">{error}</div>}
    <div className="correlation-stats"><div><span>Total groups</span><strong>{groups.length}</strong></div><div><span>Related events</span><strong>{relatedEvents}</strong></div><div><span>Run window</span><strong>{run ? `${run.window_seconds}s` : '—'}</strong></div><div><span>Result</span><strong>{run ? (run.reused ? 'Reused' : 'Saved') : 'Not run'}</strong></div></div>
    {!groups.length ? <div className="correlation-empty"><div className="empty-icon"><GitMerge size={19} /></div><strong>No correlation groups in this run</strong><span>Run the engine to compare normalized records stored in this workspace.</span></div> : <div className="correlation-body">
      <div className="correlation-group-list"><div className="correlation-list-title">GROUPS</div>{groups.map((group) => <button key={group.id} className={`correlation-group-option ${selectedGroupId === group.id ? 'selected' : ''}`} onClick={() => setSelectedGroupId(group.id)}><span className="group-mark"><Network size={15} /></span><span><strong>{group.id.slice(0, 13)}…</strong><small>{group.event_count} related events</small></span><span className="group-chevron">›</span></button>)}</div>
      <div className="correlation-detail">
        {loadingGroup ? <div className="correlation-empty"><LoaderCircle className="spin" size={18} /></div> : <>
          <div className="correlation-detail-title"><div><div className="eyebrow">CORRELATION GROUP</div><h3>{selectedGroupId}</h3></div><span className="group-count-badge">{events.length} events</span></div>
          <div className="correlated-events">{events.map((item) => <article className="correlated-event" key={`${item.upload_id}:${item.row_number}`}>
            <div className={`connection-badge ${item.connection_type}`}>{item.connection_type}</div>
            <div className="correlated-event-main"><div className="correlated-event-title"><strong>{item.event.event_type || 'Event type unavailable'}</strong><span className="category-tag">{item.category}</span><time>{formatTimestamp(item.event.timestamp)}</time></div>
              <div className="correlated-identifiers"><span>User <strong>{item.event.user_id || '—'}</strong></span><span>IP <strong>{item.event.ip_address || '—'}</strong></span><span>Device <strong>{item.event.device_id || '—'}</strong></span></div>
              <div className="correlated-source">Evidence: {item.filename} · upload {item.upload_id} · source row {item.row_number}</div>
              {item.connection_type === 'anchor' ? <div className="connection-reason anchor-reason"><ShieldQuestion size={13} /> Stable reference event for this group.</div> : <div className="connection-reason"><GitMerge size={13} /><span>{item.connection_type === 'indirect' ? 'Indirect path' : 'Direct match'} via {eventReference(item.connected_via, events)}: {item.reasons.map(reasonLabel).join(', ')}; {item.time_delta_seconds}s apart.</span></div>}
            </div>
          </article>)}</div>
          <div className="relationship-section"><div className="eyebrow">DIRECT RELATIONSHIPS · {relationships.length}</div>{relationships.map((relation, index) => <div className="relationship-row" key={`${relation.left.upload_id}:${relation.left.row_number}:${relation.right.upload_id}:${relation.right.row_number}`}><span>{eventReference(relation.left, events)}</span><GitMerge size={13} /><span>{eventReference(relation.right, events)}</span><strong>{relation.matched_identifiers.map(reasonLabel).join(' · ')}</strong><small>{relation.time_delta_seconds}s apart</small></div>)}</div>
        </>}
      </div>
    </div>}
    <div className="correlation-footnote">Matches require a valid shared identifier and timestamps within the selected window. A shared IP alone does not identify a user.</div>
  </section>
}
