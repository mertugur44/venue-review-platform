import { ApiError, requestJson } from './api'

export const assistantName = 'Taksi Durağı'

type FilterType = 'district' | 'category'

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

export interface AssistantReply {
  status: ChatStatus
  answer: string
  applied_filters: AppliedFilter[]
  sources: AssistantSource[]
}

export interface AssistantTurn {
  message: string
  reply: AssistantReply
}

export async function sendAssistantChat(message: string, turns: AssistantTurn[], signal: AbortSignal) {
  const history = turns.slice(-3).map(({ message: user_message, reply }) => ({
    user_message,
    filters: Object.fromEntries(reply.applied_filters.map(({ type, value }) => [type, value])),
    venue_ids: [...new Set(reply.sources.map(({ venue_id }) => venue_id))].slice(0, 3),
  }))
  const reply = await requestJson<AssistantReply>('/api/v1/assistant/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, history }),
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
