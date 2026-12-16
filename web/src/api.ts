export const scenarios = {
  normal: ['Standard run', 'Review a draft after two scripted calls.'],
  budget: ['Budget limit', 'Cap the run below the cost of a second reservation.'],
  interrupt: ['Interrupted call', 'Pause for reconciliation with one charge unresolved.'],
  refusal: ['Provider refusal', 'Stop immediately when the scripted provider declines.'],
  repair: ['Successful repair', 'Retry once after an invalid response.'],
  invalid: ['Invalid output', 'Stop after the initial attempt and two repairs.'],
  gate: ['Failed validation', 'Block a draft that fails the final check.'],
} as const
export type Scenario = keyof typeof scenarios
export type Brief = { summary: string; actions: string[] }
export type Sample = {
  title: string; source: string; masked: string; original: Brief; edit: Brief
  max_cost_microusd: number; workflow: string; fixture: string
}
export const statusLabel = {
  queued: 'Queued', running: 'Running', awaiting_review: 'Awaiting review',
  completed: 'Approved', rejected: 'Rejected', failed: 'Failed', refused: 'Refused',
  budget_exhausted: 'Budget exhausted', needs_reconciliation: 'Interrupted',
  cancelled: 'Cancelled', expired: 'Expired',
}
export type Status = keyof typeof statusLabel
export type Summary = {
  id: string; created_at: string; updated_at: string; scenario: Scenario; status: Status
}
export type Directory = { sample: Sample; runs: Summary[] }
export type RunEvent = { seq: number; kind: string; step: string | null; at: string; cost: number | null }
export type Detail = Summary & {
  budget: { cap: number; settled: number; reserved: number; tokens: number; calls: number }
  steps: { id: 'extract' | 'compose' | 'validate' | 'review'; status: 'pending' | 'running' | 'completed' | 'waiting' | 'failed' }[]
  masked: string; brief: Brief | null; revision: number | null; reason: string | null
  review: { review_id: string; revision: number; sha256: string; etag: string } | null
  events: RunEvent[]
}

export type Command = 'start' | 'edits' | 'decisions' | 'reconcile' | 'delete' | 'cancel' | 'logout'
export type Mutate = (action: Command, body?: object, etag?: string) => void

export class HttpError extends Error {
  constructor(readonly status: number, detail: string) {
    super(detail)
  }
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  // A dropped response can be retried with the same key, including start and approval.
  const attempt = () => fetch('/api/' + path, {
    ...init, cache: 'no-store', mode: 'same-origin', redirect: 'error',
    signal: AbortSignal.timeout(15000),
  })
  const replayable = new Headers(init.headers).has('Idempotency-Key')
  const response = await attempt().catch(error => {
    if (replayable) return attempt()
    throw error
  })
  if (!response.ok) {
    const message = (await response.json().catch(() => null))?.detail
    throw new HttpError(response.status, typeof message === 'string' ? message : 'Request denied.')
  }
  return response.status === 204 ? undefined as T : response.json()
}

export function mutate(csrf: string, id: string, action: Command, body = {}, etag?: string) {
  const root = 'runs/' + id
  const remove = action === 'delete' || action === 'logout'
  const path = action === 'start' ? 'runs' : action === 'logout' ? 'session' :
    action === 'delete' ? root : root + '/' + action
  return request<{ id: string } | undefined>(path, {
    method: remove ? 'DELETE' : 'POST',
    headers: {
      'X-CSRF-Token': csrf,
      'Idempotency-Key': crypto.randomUUID(),
      ...(etag && { 'If-Match': etag }),
      ...(!remove && { 'Content-Type': 'application/json' }),
    },
    body: remove ? undefined : JSON.stringify(body),
  })
}
