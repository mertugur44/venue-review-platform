import { ApiError, RequestTimeoutError, requestJson } from './api'

export const assistantName = 'Taksi Durağı'
export const assistantRequestTimeoutMs = 60_000
export const waitStageSlowMs = 8_000
export const waitStageProlongedMs = 20_000
export const maxCountdownDisplaySeconds = 300
export const maxCooldownSeconds = 24 * 60 * 60

// Endpoint-level provider cooldown in the current browser tab, independent of conversation state.
let activeCooldownUntil = 0

export function getActiveRetryUntil(now = Date.now()) {
  if (activeCooldownUntil <= now) {
    activeCooldownUntil = 0
    return 0
  }
  return activeCooldownUntil
}

export function recordRetryUntil(until: number, now = Date.now()) {
  const current = getActiveRetryUntil(now)
  const candidate = Number.isFinite(until) && until > now ? until : 0
  activeCooldownUntil = Math.max(current, candidate)
  return activeCooldownUntil
}

export function resetActiveRetryUntil() {
  activeCooldownUntil = 0
}

type FilterType = 'district' | 'category'
type ScoreDimension = 'taste_score' | 'price_score' | 'atmosphere_score' | 'location_score'

export interface AssistantSource {
  venue_id: number
  name: string
  url: string
  rating: number
  category: string
  district: string
  cover_photo_url: string | null
  source_type: 'short_review' | 'historical_review' | 'venue_metadata'
  snippet: string
}

interface AppliedFilter {
  type: FilterType
  label: string
  value: string
}

type ChatStatus = 'success' | 'retrieval_only' | 'insufficient_evidence' | 'no_matching_venue'

interface SearchState {
  query: string
  district: string | null
  category: string | null
  score_filters: Partial<Record<ScoreDimension, number>>
  exact_scores: ScoreDimension[]
  min_rating: number | null
  excluded_categories: string[]
  excluded_districts: string[]
  confirmed_scores: boolean
  awaiting_preference: boolean
  venue_ids: number[]
}

interface ConversationState {
  search?: SearchState | null
  recommendation?: SearchState | null
  reference_ids?: number[]
  seen_venue_keys?: number[]
  seen_limit_reached?: boolean
}

export interface AssistantReply {
  conversation?: ConversationState | null
  status: ChatStatus
  answer: string
  applied_filters: AppliedFilter[]
  score_filters?: Partial<Record<ScoreDimension, number>> | null
  exact_scores?: ScoreDimension[] | null
  sources: AssistantSource[]
}

export interface AssistantTurn {
  message: string
  reply: AssistantReply
}

export async function sendAssistantChat(
  message: string,
  turns: AssistantTurn[],
  signal: AbortSignal,
  timeoutMs = assistantRequestTimeoutMs,
) {
  const conversation = turns.at(-1)?.reply.conversation
  const history = conversation ? [] : turns.slice(-3).map(({ message: user_message, reply }) => ({
    user_message,
    filters: Object.fromEntries(reply.applied_filters.map(({ type, value }) => [type, value])),
    ...(reply.score_filters ? { score_filters: reply.score_filters } : {}),
    ...(reply.exact_scores ? { exact_scores: reply.exact_scores } : {}),
    venue_ids: [...new Set(reply.sources.map(({ venue_id }) => venue_id))].slice(0, 3),
  }))

  const controller = new AbortController()
  let timedOut = false
  const abortFromCaller = () => controller.abort(signal.reason)
  if (signal.aborted) {
    abortFromCaller()
  } else {
    signal.addEventListener('abort', abortFromCaller, { once: true })
  }
  const timer = timeoutMs > 0
    ? globalThis.setTimeout(() => {
      timedOut = true
      controller.abort(new RequestTimeoutError())
    }, timeoutMs)
    : undefined

  let reply: AssistantReply
  try {
    reply = await requestJson<AssistantReply>('/api/v1/assistant/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, history, conversation: conversation ?? {} }),
      signal: controller.signal,
    })
  } catch (error) {
    if (timedOut && !signal.aborted) throw new RequestTimeoutError()
    throw error
  } finally {
    if (timer !== undefined) globalThis.clearTimeout(timer)
    signal.removeEventListener('abort', abortFromCaller)
  }

  switch (reply.status) {
    case 'success':
    case 'retrieval_only':
    case 'insufficient_evidence':
    case 'no_matching_venue':
      return reply
    default:
      throw new Error('Unknown assistant status')
  }
}

const fallbackError = 'Mesaj gönderilemedi. Biraz sonra tekrar deneyebilirsin.'
const timeoutError = 'Yanıt beklenenden uzun sürdü. İstersen tekrar deneyebilirsin.'

function readErrorMessage(data: unknown) {
  if (typeof data !== 'object' || data === null || !('status' in data) || data.status !== 'error' || !('error' in data)) return
  const { error } = data
  if (typeof error === 'object' && error !== null && 'message' in error && typeof error.message === 'string') {
    return error.message.replaceAll('Mekan Asistanı', assistantName)
  }
}

export function loadingMessageForElapsed(elapsedMs: number) {
  if (elapsedMs >= waitStageProlongedMs) return 'Hâlâ yanıt bekleniyor; istersen vazgeçip tekrar deneyebilirsin.'
  if (elapsedMs >= waitStageSlowMs) return 'Yanıt hazırlanması normalden biraz uzun sürüyor…'
  return 'Değerlendirmelerimde arıyorum…'
}

export function retryRemainingSeconds(retryUntil: number, now = Date.now()) {
  return retryUntil > now ? Math.ceil((retryUntil - now) / 1000) : 0
}

export function parseRetryAfterSeconds(header: string | null | undefined, now = Date.now()) {
  const trimmed = header?.trim()
  if (!trimmed) return 0
  if (/^\d+$/.test(trimmed)) {
    const digits = trimmed.replace(/^0+/, '')
    if (!digits) return 0
    // Any valid positive integer beyond maxCooldownSeconds is clamped rather than dropped to 0.
    if (digits.length > 9) return maxCooldownSeconds
    const seconds = Number(digits)
    return Math.min(seconds, maxCooldownSeconds)
  }
  const parsed = Date.parse(trimmed)
  if (!Number.isFinite(parsed) || parsed <= now) return 0
  return Math.min(Math.ceil((parsed - now) / 1000), maxCooldownSeconds)
}

export function formatRetryWait(remainingSec: number) {
  if (remainingSec <= 0) return ''
  if (remainingSec <= maxCountdownDisplaySeconds) return `Yeniden göndermek için ${remainingSec} sn bekle.`
  if (remainingSec < 3600) return `Yaklaşık ${Math.ceil(remainingSec / 60)} dakika sonra tekrar deneyebilirsin.`
  if (remainingSec < maxCooldownSeconds) return `Yaklaşık ${Math.round(remainingSec / 3600)} saat sonra tekrar deneyebilirsin.`
  return 'Daha sonra tekrar deneyebilirsin.'
}

export function describeAssistantError(error: unknown, now = Date.now()) {
  if (error instanceof RequestTimeoutError) {
    return { message: timeoutError, retryUntil: 0, retryable: true }
  }
  if (!(error instanceof ApiError)) {
    return { message: fallbackError, retryUntil: 0, retryable: true }
  }

  const retrySeconds = error.status === 429 || error.status === 503
    ? parseRetryAfterSeconds(error.retryAfter, now)
    : 0
  const retryUntil = retrySeconds > 0 ? now + retrySeconds * 1000 : 0
  const message = readErrorMessage(error.data) || (error.status === 413 || error.status === 422
    ? 'Mesajın 1–500 karakter arasında olmalı.'
    : fallbackError)
  const quotaExhausted = error.status === 503 && message.includes('günlük kullanım kotası doldu')
  const longRetryWait = retrySeconds > maxCountdownDisplaySeconds
  const retryable = error.status !== 413 && error.status !== 415 && error.status !== 422 && !quotaExhausted && !longRetryWait

  return { message, retryUntil, retryable }
}
