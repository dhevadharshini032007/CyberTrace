const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api'

async function request(path, options) {
  let response
  try {
    response = await fetch(`${API_URL}${path}`, options)
  } catch {
    throw new Error('Cannot reach the CyberTrace API. Check that the backend is running.')
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try { message = (await response.json()).detail || message } catch { /* response may not be JSON */ }
    throw new Error(message)
  }
  return response.json()
}

export const getUploads = () => request('/uploads')
export const getDashboardSummary = () => request('/dashboard/summary')
export const getRecords = (id) => request(`/uploads/${id}/records?include_invalid=true`)
export const getCorrelationGroups = (runId) => request(`/correlations/groups${runId ? `?run_id=${encodeURIComponent(runId)}` : ''}`)
export const getCorrelationEvents = (groupId) => request(`/correlations/groups/${encodeURIComponent(groupId)}/events`)
export const getCorrelationRelationships = (groupId) => request(`/correlations/groups/${encodeURIComponent(groupId)}/relationships`)
export const runCorrelation = (windowSeconds) => request('/correlations/run', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ window_seconds: windowSeconds }),
})
export async function downloadOriginal(id, filename) {
  let response
  try { response = await fetch(`${API_URL}/uploads/${id}/original`) }
  catch { throw new Error('Cannot reach the CyberTrace API. Check that the backend is running.') }
  if (!response.ok) throw new Error(`Original evidence download failed (${response.status})`)
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  URL.revokeObjectURL(url)
}
export async function uploadEvidence(file, category) {
  const body = new FormData()
  body.append('file', file)
  body.append('category', category)
  return request('/uploads', { method: 'POST', body })
}
