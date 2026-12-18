export const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8001'

export async function apiRequest(path, options = {}) {
  const response = await fetch(`${API_URL}${path}`, options)
  if (!response.ok) {
    let detail = 'The request could not be completed.'
    let body
    try {
      body = await response.json()
      detail = typeof body.detail === 'string' ? body.detail : detail
    } catch {
      // Keep the generic response when the server did not return JSON.
    }
    const error = new Error(detail)
    error.status = response.status
    error.payload = body
    throw error
  }
  return response.json()
}

export async function uploadInvoice(file) {
  const form = new FormData()
  form.append('file', file)
  return apiRequest('/api/invoices/upload', { method: 'POST', body: form })
}

export async function retryInvoiceExtraction(invoiceId) {
  return apiRequest(`/api/invoices/${invoiceId}/retry-extraction`, {
    method: 'POST',
  })
}
