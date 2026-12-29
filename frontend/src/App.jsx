import { useCallback, useEffect, useState } from 'react'
import { Activity, ArrowDownToLine, ChevronRight, CircleHelp, Clock3, FileSearch, ShieldCheck } from 'lucide-react'
import { downloadOriginal, getDashboardSummary, getRecords, getUploads, uploadEvidence } from './api.js'
import Sidebar from './components/Sidebar.jsx'
import UploadPanel from './components/UploadPanel.jsx'
import EvidenceTable from './components/EvidenceTable.jsx'
import RecordsTable from './components/RecordsTable.jsx'
import CorrelationPanel from './components/CorrelationPanel.jsx'

const categoryNames = { login: 'Login logs', file_activity: 'File activity', process: 'Process logs', network: 'Network logs' }

export default function App() {
  const [uploads, setUploads] = useState([])
  const [summary, setSummary] = useState({ evidence_files: 0, normalized_records: 0, invalid_records: 0, latest_uploaded_at: null })
  const [selectedId, setSelectedId] = useState(null)
  const [rows, setRows] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const refresh = useCallback(async () => {
    const [data, dashboardSummary] = await Promise.all([getUploads(), getDashboardSummary()])
    setUploads(data.uploads)
    setSummary(dashboardSummary)
    return data.uploads
  }, [])

  useEffect(() => { refresh().catch((err) => setError(err.message)) }, [refresh])
  useEffect(() => {
    if (!selectedId) { setRows([]); return }
    getRecords(selectedId).then((data) => setRows(data.records)).catch((err) => setError(err.message))
  }, [selectedId])

  async function handleUpload(file, category) {
    setError('')
    setBusy(true)
    try {
      const result = await uploadEvidence(file, category)
      const list = await refresh()
      setSelectedId(result.id)
      setRows(result.records)
      if (result.invalid_count) setError(`${result.invalid_count} of ${result.record_count} source rows need review. They are shown below with their original evidence.`)
      else if (!list.length) setError('Upload completed, but the evidence list could not be refreshed.')
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }

  const selected = uploads.find((upload) => upload.id === selectedId) || (selectedId ? { id: selectedId, filename: 'Uploaded evidence' } : null)
  const lastUpload = summary.latest_uploaded_at

  return <div className="app-shell"><Sidebar /><main className="main-content">
    <header className="topbar"><div className="breadcrumbs"><span>Workspace</span><ChevronRight size={14} /><strong>Overview</strong></div><div className="top-actions"><span className="case-chip"><span className="case-dot" />CASE CT-2026-001</span><button className="icon-button" aria-label="Help"><CircleHelp size={18} /></button><div className="avatar top-avatar">DA</div></div></header>
    <div className="page-content"><div className="page-title-row"><div><div className="eyebrow">INVESTIGATION OVERVIEW</div><h1>Evidence workspace</h1><p>Collect, normalize, and review digital evidence for your investigation.</p></div><button className="outline-button" onClick={() => { setSelectedId(null); setError('') }}><ArrowDownToLine size={16} />New evidence</button></div>
      <div className="stats-grid">
        <div className="stat-card"><div className="stat-label">EVIDENCE FILES <span className="stat-icon blue"><FileSearch size={16} /></span></div><div className="stat-value">{summary.evidence_files}</div><div className="stat-note">Uploaded to this workspace</div></div>
        <div className="stat-card"><div className="stat-label">NORMALIZED RECORDS <span className="stat-icon violet"><Activity size={16} /></span></div><div className="stat-value">{summary.normalized_records.toLocaleString()}</div><div className="stat-note">Common event schema</div></div>
        <div className="stat-card"><div className="stat-label">NEEDS REVIEW <span className="stat-icon amber"><ShieldCheck size={16} /></span></div><div className="stat-value">{summary.invalid_records}</div><div className="stat-note">Invalid rows retained for review</div></div>
        <div className="stat-card"><div className="stat-label">LATEST UPLOAD <span className="stat-icon green"><Clock3 size={16} /></span></div><div className="stat-value small-value">{lastUpload ? new Date(lastUpload).toLocaleDateString([], { month: 'short', day: 'numeric' }) : '—'}</div><div className="stat-note">{lastUpload ? new Date(lastUpload).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }) : 'No uploads yet'}</div></div>
      </div>
      <div className="content-grid"><UploadPanel onUpload={handleUpload} busy={busy} /><div className="workflow-note"><div className="note-shield"><ShieldCheck size={17} /></div><div><strong>Evidence integrity</strong><p>Uploaded files are stored as original evidence. Their contents are parsed as data only and are never executed.</p></div></div></div>
      {error && <div className={`alert ${error.startsWith('Cannot reach') ? 'error' : 'info'}`} role="status"><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss">×</button></div>}
      <EvidenceTable uploads={uploads} selectedId={selectedId} onSelect={setSelectedId} />
      <RecordsTable upload={selected ? { ...selected, categoryLabel: categoryNames[selected.category] } : null} rows={rows} onDownload={async () => { try { await downloadOriginal(selected.id, selected.filename) } catch (err) { setError(err.message) } }} />
      <CorrelationPanel />
      <footer className="footer"><span>CyberTrace · Digital forensics workspace</span><span>Phase 1 · Evidence ingestion and normalization</span></footer>
    </div>
  </main></div>
}
