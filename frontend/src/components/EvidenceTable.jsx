import { AlertCircle, CheckCircle2, Clock3, FileJson2, FileSpreadsheet } from 'lucide-react'

const labels = { login: 'Login', file_activity: 'File activity', process: 'Process', network: 'Network' }
function formatDate(value) { return new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) }

export default function EvidenceTable({ uploads, selectedId, onSelect }) {
  return <section className="panel evidence-panel">
    <div className="panel-heading table-heading"><div><div className="eyebrow">CASE MATERIAL</div><h2>Evidence files <span className="count-pill">{uploads.length}</span></h2></div><span className="table-caption">Original files remain unchanged</span></div>
    {!uploads.length ? <div className="empty-state"><div className="empty-icon"><FileJson2 size={21} /></div><strong>No evidence uploaded yet</strong><span>Add a CSV or JSON log to begin this workspace.</span></div> : <div className="table-scroll"><table><thead><tr><th>FILE</th><th>CATEGORY</th><th>RECORDS</th><th>UPLOADED</th><th>STATUS</th></tr></thead><tbody>
      {uploads.map((upload) => <tr key={upload.id} className={selectedId === upload.id ? 'selected-row' : ''} onClick={() => onSelect(upload.id)}>
        <td><div className="file-cell"><div className={`file-icon ${upload.filename.toLowerCase().endsWith('.csv') ? 'csv' : 'json'}`}>{upload.filename.toLowerCase().endsWith('.csv') ? <FileSpreadsheet size={17} /> : <FileJson2 size={17} />}</div><div><strong>{upload.filename}</strong><small>{upload.normalized_count} normalized · {upload.invalid_count} invalid</small></div></div></td>
        <td><span className="category-tag">{labels[upload.category] || upload.category}</span></td><td className="record-number">{upload.record_count.toLocaleString()}</td><td className="date-cell">{formatDate(upload.uploaded_at)}</td>
        <td>{upload.invalid_count ? <span className="status warning"><AlertCircle size={14} />Review needed</span> : <span className="status success"><CheckCircle2 size={14} />Processed</span>}</td>
      </tr>)}
    </tbody></table></div>}
  </section>
}
