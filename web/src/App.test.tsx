import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { App } from './App'

const sample = {
  fixture: 'print-room', workflow: 'handoff', title: 'Print room handoff',
  source: 'Sample name', masked: '[PERSON_1]', max_cost_microusd: 6000,
  original: { summary: 'Original draft.', actions: ['First item'] },
  edit: { summary: 'Edited draft.', actions: ['First item', 'Another action'] },
}
const summary = { id: '40ad6346-c297-4c3b-87cb-523cf0d2fff9', status: 'awaiting_review',
  scenario: 'normal', created_at: '2025-03-28T11:32:00Z', updated_at: '2025-03-28T11:32:20Z' }
const review = { review_id: 'review-1', revision: 1, sha256: 'abc', etag: '"one"' }
const detail = {
  ...summary, review, revision: 1, reason: null, events: [], masked: sample.masked,
  budget: { calls: 2, cap: 6000, tokens: 500, settled: 1000, reserved: 0 },
  steps: ['extract', 'compose', 'validate', 'review'].map(id => ({
    id, status: id === 'review' ? 'waiting' : 'completed',
  })), brief: sample.original,
}
const json = (data: unknown, status=200) => new Response(JSON.stringify(data), { status })
const runPath = '/api/runs/' + summary.id

function mockService(extra?: (path: string, init: RequestInit) => Response | undefined) {
  const request = vi.fn(async (path: string, init: RequestInit = {}) => {
    const custom = extra?.(path, init)
    if (custom) return custom
    if (path === '/api/session') return json({ csrf: 'csrf' })
    if (path === '/api/runs') {
      return init.method === 'POST' ? json({ id: summary.id }, 202) : json({ sample, runs: [] })
    }
    if (path === runPath) return json(detail)
    throw new Error('Unexpected request')
  })
  vi.stubGlobal('fetch', request)
  return request
}

afterEach(() => {
  vi.unstubAllGlobals()
  cleanup()
  window.history.replaceState(null, '', '/')
})

it('does not read sample or runs until the one-time code is accepted', async () => {
  const user = userEvent.setup()
  const request = mockService((path, init) =>
    path === '/api/session' && init.method !== 'POST' ? json({}, 401) : undefined)
  render(<App />)
  const input = await screen.findByLabelText('Launch code')
  expect(request).toHaveBeenCalledTimes(1)
  await user.type(input, 'test-code{Enter}')
  await screen.findByRole('button', { name: 'Start run' })
  expect(JSON.parse(request.mock.calls[1][1]!.body as string)).toEqual({ token: 'test-code' })
  expect(window.location.href).not.toContain('test-code')
})

it('starts the fixture and approves only the edited revision with current ETag', async () => {
  const user = userEvent.setup()
  const edited = { ...review, review_id: 'review-2', revision: 2, sha256: 'def', etag: '"two"' }
  let current = detail
  const request = mockService((path) => {
    if (path === runPath) return json(current)
    if (path.endsWith('/edits')) {
      current = { ...detail, revision: 2, review: edited, brief: sample.edit }
      return json({ id: summary.id })
    }
    if (path.endsWith('/decisions')) return json({ id: summary.id })
  })
  render(<App />)
  await user.click(await screen.findByRole('button', { name: 'Start run' }))
  await user.click(await screen.findByRole('button', { name: 'Edit draft' }))
  await user.click(await screen.findByRole('button', { name: 'Save revision' }))
  await screen.findByText('Edited draft.')
  await user.click(await screen.findByRole('button', { name: 'Approve' }))
  await waitFor(() => expect(request.mock.calls.find(([p]) => p.endsWith('/decisions'))).toBeDefined())
  const decision = request.mock.calls.find(([p]) => p.endsWith('/decisions'))![1]!
  const headers = new Headers(decision.headers)
  expect(headers.get('If-Match')).toBe('"two"')
  expect(headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/)
  expect(headers.get('X-CSRF-Token')).toBe('csrf')
  expect(JSON.parse(decision.body as string)).toEqual({
    review_id: 'review-2', revision: 2, sha256: 'def', decision: 'approve',
  })
})

it('loads the latest revision after a stale approval without retrying it', async () => {
  const user = userEvent.setup()
  let changed = false
  const request = mockService((path) => {
    if (path.endsWith('/decisions')) {
      changed = true
      return json({ detail: 'Stale revision' }, 412)
    }
    if (path === runPath && changed) return json({ ...detail, revision: 2, brief: sample.edit })
  })
  render(<App />)
  await user.click(await screen.findByRole('button', { name: 'Start run' }))
  await user.click(await screen.findByRole('button', { name: 'Approve' }))
  await screen.findByText('Edited draft.')
  expect(screen.getByRole('alert').textContent).toMatch(/changed/i)
  expect(request.mock.calls.filter(([p]) => p.endsWith('/decisions'))).toHaveLength(1)
})

it('reuses the command key after a dropped response and sends the selected cap', async () => {
  const user = userEvent.setup()
  let attempts = 0
  const request = mockService((path, init) => {
    if (path === '/api/runs' && init.method === 'POST' && !attempts++) throw new TypeError('Connection dropped')
    return undefined
  })
  render(<App/>)
  await user.selectOptions(await screen.findByLabelText('Scenario'), 'budget')
  await user.click(screen.getByRole('button', { name: 'Start run' }))
  await screen.findByText('Original draft.')
  const starts = request.mock.calls.filter(([path, init]) => path === '/api/runs' && init?.method === 'POST')
  expect(starts).toHaveLength(2)
  expect(new Headers(starts[0][1]!.headers).get('Idempotency-Key')).toBe(
    new Headers(starts[1][1]!.headers).get('Idempotency-Key'))
  expect(JSON.parse(starts[1][1]!.body as string)).toMatchObject({ scenario: 'budget', max_cost_microusd: 1399 })
})

it('keeps a missing pinned input unavailable even when a newer sample is installed', async () => {
  const user = userEvent.setup()
  mockService(path => path === runPath ? json({
    ...detail, status: 'failed', masked: '', brief: null, revision: null, review: null,
  }) : undefined)
  render(<App/>)
  await user.click(await screen.findByRole('button', { name: 'Start run' }))
  await screen.findByText('The original sample version is unavailable.')
  expect(screen.queryByText('[PERSON_1]')).toBeNull()
  expect(screen.queryByText('Sample name')).toBeNull()
})
