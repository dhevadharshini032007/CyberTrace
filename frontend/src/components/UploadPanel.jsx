import { useRef, useState } from 'react'
import { FileUp, FolderOpen, LoaderCircle, ShieldCheck } from 'lucide-react'

const categories = [
  { id: 'login', label: 'Login logs', description: 'Authentication activity' },
  { id: 'file_activity', label: 'File activity', description: 'File access and changes' },
  { id: 'process', label: 'Process logs', description: 'Process execution events' },
  { id: 'network', label: 'Network logs', description: 'Connections and traffic' },
]

export default function UploadPanel({ onUpload, busy }) {
  const [category, setCategory] = useState('login')
  const [dragging, setDragging] = useState(false)
  const inputRef = useRef(null)
  const submit = (file) => file && onUpload(file, category)
  return <section className="panel upload-panel">
    <div className="panel-heading"><div><div className="eyebrow">INGESTION</div><h2>Add evidence</h2></div><span className="secure-label"><ShieldCheck size={15} /> Original preserved</span></div>
    <label className="field-label" htmlFor="category">Evidence category</label>
    <select id="category" value={category} onChange={(event) => setCategory(event.target.value)}>
      {categories.map((item) => <option key={item.id} value={item.id}>{item.label} — {item.description}</option>)}
    </select>
    <div className={`drop-zone ${dragging ? 'dragging' : ''}`} onDragOver={(e) => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)} onDrop={(e) => { e.preventDefault(); setDragging(false); submit(e.dataTransfer.files[0]) }}>
      <div className="upload-icon">{busy ? <LoaderCircle className="spin" size={21} /> : <FileUp size={21} />}</div>
      <strong>{busy ? 'Processing evidence…' : 'Drop a log file here'}</strong>
      <span>or <button className="text-button" disabled={busy} onClick={() => inputRef.current?.click()}>browse files</button></span>
      <small>CSV or JSON · up to 10 MB</small>
      <input ref={inputRef} type="file" accept=".csv,.json,application/json,text/csv" hidden onChange={(e) => { submit(e.target.files[0]); e.target.value = '' }} />
    </div>
  </section>
}
