import { useEffect, useRef, useState } from 'react'
import { API_URL, apiRequest, retryInvoiceExtraction, uploadInvoice } from './api'

function formatUploadedAt(value) {
  if (!value) return 'Upload time unavailable'
  const date = new Date(`${value.replace(' ', 'T')}Z`)
  if (Number.isNaN(date.getTime())) return value

  const parts = new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
    timeZone: 'UTC',
  }).formatToParts(date)
  const valueFor = (type) => parts.find((part) => part.type === type)?.value || ''

  return `${valueFor('day')} ${valueFor('month')} ${valueFor('year')}, ${valueFor('hour')}:${valueFor('minute')} ${valueFor('dayPeriod').toUpperCase()} UTC`
}

function StatusBadge({ status }) {
  const styles = {
    'READY FOR HUMAN REVIEW': {
      label: 'Ready for human review',
      badge: 'border-emerald-200 bg-emerald-50 text-emerald-800',
      dot: 'bg-emerald-500',
    },
    'NEEDS HUMAN REVIEW': {
      label: 'Needs human review',
      badge: 'border-amber-200 bg-amber-50 text-amber-900',
      dot: 'bg-amber-500',
    },
    'POSSIBLE DUPLICATE': {
      label: 'Possible duplicate',
      badge: 'border-rose-200 bg-rose-50 text-rose-800',
      dot: 'bg-rose-500',
    },
    'AI EXTRACTION FAILED': {
      label: 'AI extraction failed',
      badge: 'border-rose-200 bg-rose-50 text-rose-800',
      dot: 'bg-rose-500',
    },
    PROCESSING: {
      label: 'Processing with Gemini AI',
      badge: 'border-sky-200 bg-sky-50 text-sky-800',
      dot: 'bg-sky-500',
    },
  }
  const appearance = styles[status]
  return (
    <span className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-bold ${appearance?.badge || 'border-slate-200 bg-slate-50 text-slate-700'}`}>
      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${appearance?.dot || 'bg-slate-400'}`} aria-hidden="true" />
      {appearance?.label || status || 'Status unavailable'}
    </span>
  )
}

function ExtractionMethod({ method, compact = false }) {
  const rawMethod = typeof method === 'string' ? method.trim() : ''
  const normalized = rawMethod.toLowerCase()
  let label = 'Unknown'
  let appearance = 'border-slate-200 bg-slate-50 text-slate-700'

  if (normalized === 'gemini') {
    label = 'Gemini AI'
    appearance = 'border-violet-200 bg-violet-50 text-violet-800'
  } else if (normalized.startsWith('deterministic-fallback') || ['pymupdf', 'tesseract', 'pymupdf+tesseract'].includes(normalized)) {
    label = 'Legacy extraction (deterministic)'
    appearance = 'border-sky-200 bg-sky-50 text-sky-800'
  } else if (normalized === 'failed') {
    label = 'AI extraction failed'
    appearance = 'border-rose-200 bg-rose-50 text-rose-800'
  } else if (normalized === 'processing') {
    label = 'Processing with Gemini AI'
    appearance = 'border-sky-200 bg-sky-50 text-sky-800'
  }

  return (
    <div className={`flex ${compact ? 'flex-col items-start gap-1' : 'flex-wrap items-center gap-2'}`}>
      <span className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-semibold ${appearance}`}>
        {label}
      </span>
      {!rawMethod && <span className="text-xs text-slate-500">Not reported by the API</span>}
    </div>
  )
}

function Field({ label, name, value, onChange, type = 'text' }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-slate-500">{label}</span>
      <input
        type={type}
        value={value ?? ''}
        onChange={(event) => onChange(name, event.target.value === '' ? null : event.target.value)}
        className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-800 outline-none transition-colors focus:border-teal focus:ring-4 focus:ring-teal/10"
      />
    </label>
  )
}

function UploadView({ onUploaded }) {
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [failedInvoiceId, setFailedInvoiceId] = useState(null)
  const requestInFlight = useRef(false)

  function chooseFile(event) {
    const selected = event.target.files?.[0] || null
    const extension = selected?.name.split('.').pop()?.toLowerCase()
    if (!selected) {
      setFile(null)
      return
    }
    if (!['pdf', 'jpg', 'jpeg', 'png'].includes(extension)) {
      setFile(null)
      setError('Unsupported file type. Choose a PDF, JPG, JPEG or PNG.')
      return
    }
    if (selected.size === 0) {
      setFile(null)
      setError('The selected file is empty.')
      return
    }
    if (selected.size > 10 * 1024 * 1024) {
      setFile(null)
      setError('The selected file exceeds the 10 MB upload limit.')
      return
    }
    setError('')
    setFailedInvoiceId(null)
    setFile(selected)
  }

  async function submit(event) {
    event.preventDefault()
    if (!file || requestInFlight.current) return
    requestInFlight.current = true
    setBusy(true)
    setError('')
    try {
      const result = await uploadInvoice(file)
      onUploaded(result)
    } catch (err) {
      setError(err.message)
      setFailedInvoiceId(err.payload?.invoice_id || null)
    } finally {
      requestInFlight.current = false
      setBusy(false)
    }
  }

  async function retry() {
    if (!failedInvoiceId || requestInFlight.current) return
    requestInFlight.current = true
    setBusy(true)
    setError('')
    try {
      const result = await retryInvoiceExtraction(failedInvoiceId)
      onUploaded(result)
    } catch (err) {
      setError(err.message)
      setFailedInvoiceId(err.payload?.invoice_id || failedInvoiceId)
    } finally {
      requestInFlight.current = false
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-3xl rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-8">
      <p className="text-sm font-semibold text-teal">Accounts review</p>
      <h1 className="mt-1 text-2xl font-bold tracking-tight text-navy">Upload an invoice</h1>
      <p className="mt-2 text-sm text-slate-600">PDF, JPG, JPEG or PNG. Maximum 10 MB.</p>
      <form onSubmit={submit} className="mt-6">
        <label className="flex min-h-48 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 px-4 text-center transition-colors hover:border-teal hover:bg-teal/5 focus-within:border-teal focus-within:ring-4 focus-within:ring-teal/10">
          <span className="text-4xl text-teal">↑</span>
          <span className="mt-3 break-all font-semibold text-navy">{file ? file.name : 'Choose invoice document'}</span>
          <span className="mt-1 text-xs text-slate-500">No payment is authorized by upload or review.</span>
          <input className="hidden" type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" onChange={chooseFile} disabled={busy} />
        </label>
        {error && <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800" role="alert">{error}</div>}
        {failedInvoiceId && (
          <div className="mt-4 space-y-3 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
            <p>AI extraction failed. The original document is saved and can be retried.</p>
            <div className="flex flex-wrap gap-4">
              <button type="button" onClick={retry} disabled={busy} className="font-bold underline disabled:opacity-50">
                {busy ? 'Retrying with Gemini AI…' : 'Retry AI Extraction'}
              </button>
              <a href={`${API_URL}/api/invoices/${failedInvoiceId}/document`} target="_blank" rel="noreferrer" className="font-semibold underline">
                View original document
              </a>
            </div>
          </div>
        )}
        <button type="submit" disabled={!file || busy} className="mt-5 min-h-11 rounded-lg bg-teal px-5 py-3 text-sm font-bold text-white transition-colors hover:bg-teal/90 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-teal/20 disabled:cursor-not-allowed disabled:opacity-50">
          {busy ? 'Processing document…' : 'Extract invoice'}
        </button>
      </form>
    </div>
  )
}

function Dashboard({ invoices, loading, error, onRetry, onOpen, onUpload }) {
  const waiting = invoices.filter((item) => item.review_status === 'NEEDS HUMAN REVIEW').length
  const duplicate = invoices.filter((item) => item.review_status === 'POSSIBLE DUPLICATE').length
  const metrics = [
    { label: 'Total Invoices', count: invoices.length, detail: 'In review history', accent: 'border-l-slate-400' },
    { label: 'Need Human Review', count: waiting, detail: 'Require clerk attention', accent: 'border-l-amber-500' },
    { label: 'Possible Duplicates', count: duplicate, detail: 'Check the earlier record', accent: 'border-l-rose-500' },
  ]

  return (
    <div className="space-y-7 sm:space-y-8">
      <div className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-teal">Accounts review</p>
          <h1 className="mt-2 text-3xl font-bold tracking-tight text-navy sm:text-4xl">Invoice dashboard</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
            Review extracted details, validation flags and duplicate indicators before taking any next steps.
          </p>
        </div>
        <button
          type="button"
          onClick={onUpload}
          className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-lg bg-teal px-5 py-3 text-sm font-bold text-white shadow-sm transition-colors hover:bg-teal/90 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-teal/20 sm:w-auto"
        >
          <span aria-hidden="true" className="text-lg leading-none">+</span>
          Upload invoice
        </button>
      </div>

      <div className="grid gap-3 sm:grid-cols-3 sm:gap-4">
        {metrics.map((metric) => (
          <article key={metric.label} className={`rounded-xl border border-slate-200 border-l-4 ${metric.accent} bg-white p-4 shadow-sm sm:p-5`}>
            <p className="text-sm font-semibold text-slate-600">{metric.label}</p>
            <p className="mt-2 text-3xl font-bold tracking-tight text-navy" aria-live="polite">
              {loading && invoices.length === 0 ? '—' : metric.count}
            </p>
            <p className="mt-1 text-xs text-slate-500">{metric.detail}</p>
          </article>
        ))}
      </div>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm" aria-labelledby="invoice-history-heading">
        <div className="flex flex-col gap-1 border-b border-slate-200 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div>
            <h2 id="invoice-history-heading" className="font-bold text-navy">Recent invoices</h2>
            <p className="mt-1 text-xs text-slate-500">Select a record to review its extracted details.</p>
            <p className="mt-1 text-xs leading-5 text-slate-600">
              Extraction method indicates how invoice information was obtained. Extracted information remains subject to validation and human review.
            </p>
          </div>
          {loading && invoices.length > 0 && <p className="text-xs font-medium text-slate-500" role="status">Refreshing invoice history…</p>}
        </div>

        {error && (
          <div className="flex flex-col gap-3 border-b border-rose-200 bg-rose-50 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5" role="alert">
            <p className="text-sm leading-5 text-rose-800">
              Could not {invoices.length ? 'refresh' : 'load'} invoice history: {error}
              {invoices.length > 0 ? ' Showing the last loaded records.' : ''}
            </p>
            <button
              type="button"
              onClick={onRetry}
              disabled={loading}
              className="min-h-10 shrink-0 rounded-lg border border-rose-300 bg-white px-4 py-2 text-sm font-bold text-rose-800 transition-colors hover:bg-rose-100 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-rose-200 disabled:opacity-60"
            >
              {loading ? 'Retrying…' : 'Retry'}
            </button>
          </div>
        )}

        {loading && invoices.length === 0 ? (
          <div className="px-5 py-12 text-center" role="status" aria-live="polite">
            <div className="mx-auto grid h-10 w-10 place-items-center rounded-full bg-teal/10 text-sm font-bold text-teal" aria-hidden="true">SD</div>
            <p className="mt-3 text-sm font-medium text-slate-700">Loading invoice history…</p>
            <p className="mt-1 text-xs text-slate-500">Connecting to the review workspace.</p>
          </div>
        ) : error && invoices.length === 0 ? (
          <div className="px-5 py-10 text-center">
            <p className="font-semibold text-slate-800">Invoice history is unavailable</p>
            <p className="mt-1 text-sm text-slate-600">Restore the backend connection, then retry.</p>
          </div>
        ) : invoices.length === 0 ? (
          <div className="px-5 py-12 text-center">
            <div className="mx-auto grid h-12 w-12 place-items-center rounded-full bg-teal/10 text-xl font-bold text-teal" aria-hidden="true">+</div>
            <p className="mt-4 font-semibold text-navy">No invoices uploaded yet</p>
            <p className="mt-1 text-sm text-slate-600">Upload a PDF or image to begin human review.</p>
            <button
              type="button"
              onClick={onUpload}
              className="mt-5 min-h-10 rounded-lg border border-teal/30 px-4 py-2 text-sm font-bold text-teal transition-colors hover:bg-teal/5 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-teal/15"
            >
              Upload invoice
            </button>
          </div>
        ) : (
          <>
            <div className="divide-y divide-slate-100 lg:hidden">
              {invoices.map((invoice) => (
                <button
                  type="button"
                  key={invoice.invoice_id}
                  onClick={() => onOpen(invoice)}
                  aria-label={`Review invoice ${invoice.invoice_id}: ${invoice.original_filename}`}
                  className="block w-full px-4 py-4 text-left transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-teal"
                >
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0">
                      <p className="break-words font-semibold text-navy">{invoice.original_filename}</p>
                      <p className="mt-1 text-xs text-slate-500">ID {invoice.invoice_id} · Uploaded {formatUploadedAt(invoice.created_at)}</p>
                    </div>
                    <StatusBadge status={invoice.review_status} />
                  </div>
                  <div className="mt-4 grid grid-cols-2 gap-3 text-sm">
                    <div className="min-w-0">
                      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Vendor</p>
                      <p className="mt-1 truncate text-slate-800">{invoice.extracted?.vendor || 'Unknown vendor'}</p>
                    </div>
                    <div className="min-w-0">
                      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Invoice number</p>
                      <p className="mt-1 truncate text-slate-800">{invoice.extracted?.invoice_number || 'Not extracted'}</p>
                    </div>
                  </div>
                  <div className="mt-3 border-t border-slate-100 pt-3">
                    <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Extraction method</p>
                    <ExtractionMethod method={invoice.extraction_method} compact />
                  </div>
                </button>
              ))}
            </div>

            <div className="hidden overflow-x-auto lg:block">
              <table className="w-full min-w-[900px] text-left text-sm">
                <thead className="bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th scope="col" className="px-5 py-3.5">Document</th>
                    <th scope="col" className="px-5 py-3.5">Vendor</th>
                    <th scope="col" className="px-5 py-3.5">Invoice number</th>
                    <th scope="col" className="px-5 py-3.5">Extraction method</th>
                    <th scope="col" className="px-5 py-3.5">Review status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {invoices.map((invoice) => (
                    <tr
                      key={invoice.invoice_id}
                      role="button"
                      tabIndex={0}
                      aria-label={`Review invoice ${invoice.invoice_id}: ${invoice.original_filename}`}
                      onClick={() => onOpen(invoice)}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault()
                          onOpen(invoice)
                        }
                      }}
                      className="cursor-pointer transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-teal"
                    >
                      <td className="max-w-[260px] px-5 py-4">
                        <p className="truncate font-semibold text-navy" title={invoice.original_filename}>{invoice.original_filename}</p>
                        <p className="mt-1 text-xs text-slate-500">ID {invoice.invoice_id} · {formatUploadedAt(invoice.created_at)}</p>
                      </td>
                      <td className="max-w-[180px] truncate px-5 py-4 text-slate-700">{invoice.extracted?.vendor || 'Unknown vendor'}</td>
                      <td className="px-5 py-4 text-slate-700">{invoice.extracted?.invoice_number || 'Not extracted'}</td>
                      <td className="px-5 py-4"><ExtractionMethod method={invoice.extraction_method} compact /></td>
                      <td className="px-5 py-4"><StatusBadge status={invoice.review_status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </div>
  )
}

function FailedExtractionView({ invoice, onSaved, onBack }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const requestInFlight = useRef(false)

  async function retry() {
    if (requestInFlight.current) return
    requestInFlight.current = true
    setBusy(true)
    setError('')
    try {
      onSaved(await retryInvoiceExtraction(invoice.invoice_id))
    } catch (err) {
      setError(err.message)
    } finally {
      requestInFlight.current = false
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <button type="button" onClick={onBack} className="min-h-10 rounded-lg px-2 text-sm font-semibold text-teal">
        ← Back to dashboard
      </button>
      <section className="rounded-2xl border border-rose-200 bg-white p-5 shadow-sm sm:p-7">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-rose-700">Invoice ID {invoice.invoice_id}</p>
        <h1 className="mt-2 break-words text-2xl font-bold text-navy">{invoice.original_filename}</h1>
        <div className="mt-4"><StatusBadge status={invoice.review_status} /></div>
        <p className="mt-4 text-sm leading-6 text-slate-700">
          Gemini AI did not return a valid extraction. No invoice fields were extracted or substituted.
          The original document remains available; resolve the provider issue and retry.
        </p>
        {error && <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800" role="alert">{error}</p>}
        <div className="mt-5 flex flex-wrap gap-4">
          <button type="button" onClick={retry} disabled={busy} className="min-h-11 rounded-lg bg-teal px-5 py-2.5 text-sm font-bold text-white disabled:cursor-not-allowed disabled:opacity-50">
            {busy ? 'Retrying with Gemini AI…' : 'Retry AI Extraction'}
          </button>
          <a href={`${API_URL}/api/invoices/${invoice.invoice_id}/document`} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center font-semibold text-teal underline">
            View original document
          </a>
        </div>
      </section>
    </div>
  )
}

function DetailView(props) {
  if (!props.invoice.extracted) {
    return <FailedExtractionView {...props} />
  }
  return <InvoiceReviewView {...props} />
}

function InvoiceReviewView({ invoice, allInvoices, onSaved, onBack }) {
  const [draft, setDraft] = useState(JSON.parse(JSON.stringify(invoice.extracted)))
  const [notes, setNotes] = useState(invoice.review_notes || '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const duplicateCandidates = invoice.duplicate_candidates || []
  const originalExtracted = invoice.original_extracted || invoice.extracted

  function setField(name, value) {
    setDraft((current) => ({ ...current, [name]: value }))
  }

  async function save(markReviewed) {
    setSaving(true)
    setError('')
    try {
      const updated = await apiRequest(`/api/invoices/${invoice.invoice_id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ extracted: draft, review_notes: notes, mark_reviewed: markReviewed }),
      })
      onSaved(updated)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  function updateItem(index, name, value) {
    setDraft((current) => ({
      ...current,
      line_items: current.line_items.map((item, i) => i === index ? { ...item, [name]: value } : item),
    }))
  }

  function addLineItem() {
    setDraft((current) => ({
      ...current,
      line_items: [
        ...(current.line_items || []),
        { description: null, quantity: null, unit_price: null, line_total: null, uncertain: true },
      ],
    }))
  }

  return (
    <div className="space-y-6">
      <button
        type="button"
        onClick={onBack}
        className="inline-flex min-h-10 items-center gap-2 rounded-lg px-2 text-sm font-semibold text-teal transition-colors hover:bg-teal/5 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-teal/15"
      >
        <span aria-hidden="true">←</span> Back to dashboard
      </button>

      <header className="flex flex-col gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:flex-row sm:items-start sm:justify-between sm:p-6">
        <div className="min-w-0">
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-teal">Invoice review · ID {invoice.invoice_id}</p>
          <h1 className="mt-2 break-words text-2xl font-bold tracking-tight text-navy sm:text-3xl">{invoice.original_filename}</h1>
          <p className="mt-2 text-sm text-slate-600">Uploaded {formatUploadedAt(invoice.created_at)}</p>
          <div className="mt-3">
            <ExtractionMethod method={invoice.extraction_method} />
          </div>
        </div>
        <div className="flex shrink-0 flex-col items-start gap-2 sm:items-end">
          <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Review status</span>
          <StatusBadge status={invoice.review_status} />
        </div>
      </header>

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-5">
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6" aria-labelledby="invoice-details-heading">
            <div className="mb-5">
              <h2 id="invoice-details-heading" className="text-lg font-bold text-navy">Invoice details</h2>
              <p className="mt-1 text-sm text-slate-600">Check and correct the extracted supplier and date information.</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Vendor" name="vendor" value={draft.vendor} onChange={setField} />
              <Field label="Invoice number" name="invoice_number" value={draft.invoice_number} onChange={setField} />
              <Field label="Invoice date" name="invoice_date" value={draft.invoice_date} onChange={setField} type="date" />
              <Field label="Due date" name="due_date" value={draft.due_date} onChange={setField} type="date" />
            </div>
          </section>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm" aria-labelledby="line-items-heading">
            <div className="border-b border-slate-200 px-5 py-4 sm:px-6">
              <h2 id="line-items-heading" className="text-lg font-bold text-navy">Line items</h2>
              <p className="mt-1 text-sm text-slate-600">Review descriptions, quantities and amounts.</p>
            </div>

            <div className="space-y-3 p-4 md:hidden">
              {(draft.line_items || []).map((item, index) => (
                <div key={index} className="grid gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4 sm:grid-cols-2">
                  <label className="block sm:col-span-2">
                    <span className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-slate-500">Description</span>
                    <input
                      value={item.description || ''}
                      aria-label={`Line item ${index + 1} description`}
                      onChange={(event) => updateItem(index, 'description', event.target.value)}
                      className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-teal focus:ring-4 focus:ring-teal/10"
                    />
                  </label>
                  {[
                    ['Quantity', 'quantity'],
                    ['Unit price', 'unit_price'],
                    ['Line total', 'line_total'],
                  ].map(([label, name]) => (
                    <label key={name} className="block">
                      <span className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-slate-500">{label}</span>
                      <input
                        type="number"
                        step="any"
                        value={item[name] ?? ''}
                        aria-label={`Line item ${index + 1} ${label.toLowerCase()}`}
                        onChange={(event) => updateItem(index, name, event.target.value === '' ? null : Number(event.target.value))}
                        className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-teal focus:ring-4 focus:ring-teal/10"
                      />
                    </label>
                  ))}
                </div>
              ))}
              {(!draft.line_items || draft.line_items.length === 0) && (
                <p className="rounded-xl border border-dashed border-slate-300 px-4 py-6 text-center text-sm text-slate-600">
                  No line items extracted. Add a line item to enter a correction.
                </p>
              )}
            </div>

            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[640px] text-sm">
                <thead className="bg-slate-50 text-left text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th scope="col" className="px-4 py-3">Description</th>
                    <th scope="col" className="px-4 py-3">Quantity</th>
                    <th scope="col" className="px-4 py-3">Unit price</th>
                    <th scope="col" className="px-4 py-3">Line total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(draft.line_items || []).map((item, index) => (
                    <tr key={index}>
                      <td className="px-4 py-3">
                        <input
                          value={item.description || ''}
                          aria-label={`Line item ${index + 1} description`}
                          onChange={(event) => updateItem(index, 'description', event.target.value)}
                          className="min-h-10 w-56 rounded-lg border border-slate-300 px-3 py-2 outline-none focus:border-teal focus:ring-4 focus:ring-teal/10"
                        />
                      </td>
                      {[
                        ['quantity', 'Quantity'],
                        ['unit_price', 'Unit price'],
                        ['line_total', 'Line total'],
                      ].map(([name, label]) => (
                        <td key={name} className="px-4 py-3">
                          <input
                            type="number"
                            step="any"
                            value={item[name] ?? ''}
                            aria-label={`Line item ${index + 1} ${label.toLowerCase()}`}
                            onChange={(event) => updateItem(index, name, event.target.value === '' ? null : Number(event.target.value))}
                            className="min-h-10 w-28 rounded-lg border border-slate-300 px-3 py-2 outline-none focus:border-teal focus:ring-4 focus:ring-teal/10"
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                  {(!draft.line_items || draft.line_items.length === 0) && (
                    <tr><td className="px-4 py-6 text-center text-slate-600" colSpan="4">No line items extracted. Add a line item to enter a correction.</td></tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className="border-t border-slate-100 p-4">
              <button
                type="button"
                onClick={addLineItem}
                className="min-h-10 rounded-lg border border-slate-300 px-4 py-2 text-sm font-bold text-slate-700 transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-teal/15"
              >
                Add line item
              </button>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6" aria-labelledby="invoice-totals-heading">
            <div className="mb-5">
              <h2 id="invoice-totals-heading" className="text-lg font-bold text-navy">Invoice totals</h2>
              <p className="mt-1 text-sm text-slate-600">Amounts are editable and checked during review.</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Subtotal" name="subtotal" value={draft.subtotal} onChange={(name, value) => setField(name, value === null ? null : Number(value))} type="number" />
              <Field label="Tax" name="tax" value={draft.tax} onChange={(name, value) => setField(name, value === null ? null : Number(value))} type="number" />
              <div className="rounded-xl border border-teal/20 bg-teal/5 p-4 sm:col-span-2">
                <Field label="Total amount" name="total_amount" value={draft.total_amount} onChange={(name, value) => setField(name, value === null ? null : Number(value))} type="number" />
              </div>
            </div>
          </section>
        </div>

        <aside className="min-w-0 space-y-5">
          <details className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
            <summary className="cursor-pointer px-5 py-4 font-bold text-navy">
              Original extracted values (read-only)
            </summary>
            <dl className="grid gap-3 border-t border-slate-100 p-5 text-sm sm:grid-cols-2">
              {[
                ['Vendor', originalExtracted.vendor],
                ['Invoice number', originalExtracted.invoice_number],
                ['Invoice date', originalExtracted.invoice_date],
                ['Due date', originalExtracted.due_date],
                ['Subtotal', originalExtracted.subtotal],
                ['Tax', originalExtracted.tax],
                ['Total amount', originalExtracted.total_amount],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt className="text-xs font-bold uppercase tracking-wide text-slate-500">{label}</dt>
                  <dd className="mt-1 break-words text-slate-800">{value ?? 'Not extracted'}</dd>
                </div>
              ))}
              <div className="sm:col-span-2">
                <dt className="text-xs font-bold uppercase tracking-wide text-slate-500">Line items</dt>
                <dd className="mt-1 space-y-2 text-slate-800">
                  {(originalExtracted.line_items || []).length === 0 ? 'None extracted' : (
                    originalExtracted.line_items.map((item, index) => (
                      <p key={index}>
                        {item.description || 'Unlabeled item'} — quantity {item.quantity ?? 'unknown'},
                        unit price {item.unit_price ?? 'unknown'}, amount {item.line_total ?? 'unknown'}
                      </p>
                    ))
                  )}
                </dd>
              </div>
            </dl>
          </details>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm" aria-labelledby="validation-heading">
            <div className="border-b border-slate-200 px-5 py-4">
              <h2 id="validation-heading" className="font-bold text-navy">Validation warnings</h2>
            </div>
            <div className="space-y-3 p-5">
              {invoice.warnings.length === 0 && (
                <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
                  No validation warnings detected.
                </p>
              )}
              {invoice.warnings.map((warning, index) => (
                <div key={index} className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
                  <p className="font-bold text-amber-950">{warning.code}</p>
                  <p className="mt-1 leading-5 text-amber-900">{warning.message}</p>
                </div>
              ))}
            </div>
          </section>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm" aria-labelledby="duplicate-heading">
            <div className="border-b border-slate-200 px-5 py-4">
              <h2 id="duplicate-heading" className="font-bold text-navy">Possible duplicate of</h2>
            </div>
            <div className="space-y-3 p-5">
              {duplicateCandidates.length === 0 ? (
                <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm leading-5 text-emerald-800">
                  No earlier matching invoice found.
                </p>
              ) : (
                duplicateCandidates.map((candidate) => {
                  const earlierInvoice = allInvoices.find((item) => item.invoice_id === candidate.invoice_id)
                  return (
                    <div key={candidate.invoice_id} className="space-y-3 text-sm">
                      <div className="rounded-xl border border-rose-200 bg-rose-50 p-4">
                        <p className="text-[11px] font-bold uppercase tracking-wider text-rose-800">Current upload · possible later record</p>
                        <p className="mt-2 break-words font-semibold text-rose-950">ID {invoice.invoice_id} — {invoice.original_filename}</p>
                        <p className="mt-1 text-xs text-rose-800">Uploaded {formatUploadedAt(invoice.created_at)}</p>
                      </div>
                      <div className="rounded-xl border border-teal/20 bg-teal/5 p-4">
                        <p className="text-[11px] font-bold uppercase tracking-wider text-teal">Original matching invoice</p>
                        <p className="mt-2 break-words font-semibold text-navy">ID {candidate.invoice_id} — {candidate.original_filename}</p>
                        <p className="mt-1 text-xs text-slate-600">
                          Uploaded {formatUploadedAt(earlierInvoice?.created_at)}
                        </p>
                      </div>
                      {candidate.reasons?.length > 0 && (
                        <p className="px-1 leading-5 text-slate-600">Matched on: {candidate.reasons.join(', ')}.</p>
                      )}
                    </div>
                  )
                })
              )}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm" aria-labelledby="human-review-heading">
            <h2 id="human-review-heading" className="font-bold text-navy">Human review</h2>
            <label className="mt-4 block">
              <span className="mb-2 block text-sm font-semibold text-slate-700">Review notes</span>
              <textarea
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
                rows="4"
                className="w-full resize-y rounded-lg border border-slate-300 px-3 py-2.5 text-sm outline-none focus:border-teal focus:ring-4 focus:ring-teal/10"
              />
            </label>
            {error && <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800" role="alert">{error}</p>}
            <button
              type="button"
              onClick={() => save(false)}
              disabled={saving}
              className="mt-4 min-h-11 w-full rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-bold text-slate-800 transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-teal/15 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {saving ? 'Saving…' : 'Save corrections'}
            </button>
            <button
              type="button"
              onClick={() => save(true)}
              disabled={saving}
              className="mt-2 min-h-11 w-full rounded-lg bg-navy px-4 py-2.5 text-sm font-bold text-white transition-colors hover:bg-navy/90 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-navy/20 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {saving ? 'Saving…' : 'Mark reviewed'}
            </button>
            <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-950">
              Marking reviewed records human review only. It does not approve or initiate payment.
            </p>
          </section>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm" aria-labelledby="original-document-heading">
            <div className="border-b border-slate-200 px-5 py-4">
              <h2 id="original-document-heading" className="font-bold text-navy">Original document</h2>
            </div>
            {invoice.original_filename?.toLowerCase().endsWith('.pdf') ? (
              <iframe title="Original invoice document" src={`${API_URL}/api/invoices/${invoice.invoice_id}/document`} className="h-[360px] w-full sm:h-[500px]" />
            ) : (
              <img src={`${API_URL}/api/invoices/${invoice.invoice_id}/document`} alt="Original invoice document" className="max-h-[500px] w-full object-contain p-3" />
            )}
          </section>
        </aside>
      </div>
    </div>
  )
}

export default function App() {
  const [screen, setScreen] = useState('dashboard')
  const [invoices, setInvoices] = useState([])
  const [selected, setSelected] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  async function refresh() {
    setLoading(true)
    setLoadError('')
    try {
      setInvoices(await apiRequest('/api/invoices'))
    } catch (error) {
      setLoadError(error.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { refresh() }, [])

  function openInvoice(invoice) {
    setSelected(invoice)
    setScreen('detail')
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <button
            type="button"
            onClick={() => setScreen('dashboard')}
            aria-label="SmartDocs home"
            className="flex min-h-10 items-center gap-2.5 rounded-lg font-bold text-navy focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-teal/15"
          >
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-teal text-sm font-bold text-white shadow-sm">S</span>
            <span className="text-lg tracking-tight">SmartDocs</span>
          </button>
          <span className="text-right text-[10px] font-bold uppercase tracking-[0.12em] text-slate-500 sm:text-xs sm:tracking-wider">Human review required</span>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8">
        {screen === 'dashboard' && <Dashboard invoices={invoices} loading={loading} error={loadError} onRetry={refresh} onOpen={openInvoice} onUpload={() => setScreen('upload')} />}
        {screen === 'upload' && <UploadView onUploaded={(invoice) => { setInvoices((current) => [invoice, ...current]); setSelected(invoice); setScreen('detail') }} />}
        {screen === 'detail' && selected && <DetailView invoice={selected} allInvoices={invoices} onBack={() => { refresh(); setScreen('dashboard') }} onSaved={(updated) => { setSelected(updated); setInvoices((current) => current.map((item) => item.invoice_id === updated.invoice_id ? updated : item)) }} />}
      </main>
    </div>
  )
}
