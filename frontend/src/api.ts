import type { AnalysisResult, ApiErrorBody, Health, JobStatus } from './types'

/** Error with a message that can be shown to the user as is. */
export class ApiError extends Error {
  code: string
  status: number
  constructor(code: string, message: string, status = 0) {
    super(message)
    this.code = code
    this.status = status
  }
}

const OFFLINE = new ApiError(
  'network',
  "Can't reach the server. Check your internet connection and try again.",
)

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, init)
  } catch {
    throw OFFLINE
  }
  if (res.status === 204) return undefined as T
  let body: unknown = null
  try {
    body = await res.json()
  } catch {
    /* not JSON (e.g. a proxy error page) */
  }
  if (!res.ok) {
    const err = (body as { error?: ApiErrorBody } | null)?.error
    throw new ApiError(
      err?.code ?? 'http_' + res.status,
      err?.message ?? `The server returned an error (${res.status}). Please try again.`,
      res.status,
    )
  }
  return body as T
}

export const getHealth = () => request<Health>('/api/health')
export const getStatus = (id: string) => request<JobStatus>(`/api/jobs/${id}`)
export const getResult = (id: string) => request<AnalysisResult>(`/api/jobs/${id}/result`)
export const deleteJob = (id: string) => request<void>(`/api/jobs/${id}`, { method: 'DELETE' })

/**
 * Upload with progress. fetch() can't report upload progress, so this uses XHR.
 * Returns the new job's status; `abort` cancels the upload.
 */
export function uploadVideo(
  file: File,
  onProgress: (fraction: number) => void,
): { promise: Promise<JobStatus>; abort: () => void } {
  const xhr = new XMLHttpRequest()
  const promise = new Promise<JobStatus>((resolve, reject) => {
    xhr.open('POST', '/api/jobs')
    xhr.responseType = 'json'
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total)
    }
    xhr.onload = () => {
      const body = xhr.response as (JobStatus & { error?: ApiErrorBody }) | null
      if (xhr.status >= 200 && xhr.status < 300 && body) resolve(body)
      else
        reject(
          new ApiError(
            body?.error?.code ?? 'http_' + xhr.status,
            body?.error?.message ?? `Upload failed (${xhr.status}). Please try again.`,
            xhr.status,
          ),
        )
    }
    xhr.onerror = () => reject(OFFLINE)
    xhr.onabort = () => reject(new ApiError('aborted', 'Upload cancelled.'))
    const form = new FormData()
    form.append('file', file)
    xhr.send(form)
  })
  return { promise, abort: () => xhr.abort() }
}
