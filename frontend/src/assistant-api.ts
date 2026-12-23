import { ApiError, requestJson } from './api'

export const assistantName = 'Taksi Durağı'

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

export async function sendAssistantChat(message: string, turns: AssistantTurn[], signal: AbortSignal) {
  const conversation = turns.at(-1)?.reply.conversation
  const history = conversation ? [] : turns.slice(-3).map(({ message: user_message, reply }) => ({
    user_message,
    filters: Object.fromEntries(reply.applied_filters.map(({ type, value }) => [type, value])),
    ...(reply.score_filters ? { score_filters: reply.score_filters } : {}),
    ...(reply.exact_scores ? { exact_scores: reply.exact_scores } : {}),
    venue_ids: [...new Set(reply.sources.map(({ venue_id }) => venue_id))].slice(0, 3),
  }))
  const reply = await requestJson<AssistantReply>('/api/v1/assistant/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, history, conversation: conversation ?? {} }),
    signal,
  })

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

function readErrorMessage(data: unknown) {
  if (typeof data !== 'object' || data === null || !('status' in data) || data.status !== 'error' || !('error' in data)) return
  const { error } = data
  if (typeof error === 'object' && error !== null && 'message' in error && typeof error.message === 'string') {
    return error.message.replaceAll('Mekan Asistanı', assistantName)
  }
}

export function describeAssistantError(error: unknown) {
  if (!(error instanceof ApiError)) return { message: fallbackError, retryUntil: 0 }

  const retry = error.status === 429 || error.status === 503 ? error.retryAfter?.trim() : undefined
  const now = Date.now()
  const retryTime = retry ? (/^\d+$/.test(retry) ? now + Number(retry) * 1000 : Date.parse(retry)) : 0
  const retryUntil = Number.isFinite(retryTime) && retryTime > now ? retryTime : 0
  const message = readErrorMessage(error.data) || (error.status === 413 || error.status === 422
    ? 'Mesajın 1–500 karakter arasında olmalı.'
    : fallbackError)

  return { message, retryUntil }
}
