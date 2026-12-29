import { Fragment, useState } from 'react'
import { AlertCircle, ArrowDownToLine, ArrowUpDown } from 'lucide-react'

function display(value) { return value === null || value === undefined || value === '' ? '—' : String(value) }
function date(value) { return value ? new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' }) + ' UTC' : '—' }

export default function RecordsTable({ upload, rows, onDownload }) {
  const [expandedRows, setExpandedRows] = useState({})
  if (!upload) return <section className="panel records-panel"><div className="records-empty"><div className="empty-icon"><ArrowUpDown size={20} /></div><strong>Normalized event records</strong><span>Select an evidence file above to inspect its normalized records.</span></div></section>
  return <section className="panel records-panel"><div className="panel-heading table-heading"><div><div className="eyebrow">NORMALIZED VIEW</div><h2>Event records <span className="count-pill">{rows.length}</span></h2></div><div className="records-actions"><span className="table-caption">{upload.filename}</span><button className="download-button" onClick={onDownload}><ArrowDownToLine size={13} />Original evidence</button></div></div>
    {!rows.length ? <div className="empty-state"><strong>No records to display</strong></div> : <div className="table-scroll records-scroll"><table><thead><tr><th>TIME (UTC)</th><th>EVENT ID</th><th>EVENT TYPE</th><th>USER</th><th>IP ADDRESS</th><th>DEVICE</th><th>RECORD</th></tr></thead><tbody>
      {rows.map((row) => { const event = row.normalized; const expanded = expandedRows[row.row_number]; return <Fragment key={row.row_number}><tr className={row.issue ? 'invalid-row' : ''}>
        {row.issue ? <td colSpan="7"><div className="issue-row"><AlertCircle size={16} /><div><strong>Source row {row.row_number} could not be normalized</strong><span>{row.issue}</span><code>{JSON.stringify(row.raw_evidence)}</code></div></div></td> : <><td className="date-cell">{date(event.timestamp)}</td><td className="mono">{display(event.event_id)}</td><td><span className="event-type">{display(event.event_type)}</span></td><td>{display(event.user_id)}</td><td className="mono">{display(event.ip_address)}</td><td>{display(event.device_id)}</td><td><button className="row-link" onClick={() => setExpandedRows((previous) => ({ ...previous, [row.row_number]: !expanded }))}>{expanded ? 'Hide source row' : `View source row ${row.row_number}`}</button></td></>}
      </tr>{event && expanded && <tr className="raw-source-row"><td colSpan="7"><div className="raw-source-box"><strong>Original evidence · source row {row.row_number}</strong><pre>{JSON.stringify(event.raw_evidence, null, 2)}</pre></div></td></tr>}</Fragment> })}
    </tbody></table></div>}
    <div className="record-footnote"><span>Normalized data retains original timestamp values and raw source fields.</span><span>All times displayed in UTC</span></div>
  </section>
}
