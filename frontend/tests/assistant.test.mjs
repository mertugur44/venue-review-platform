import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ApiError, RequestTimeoutError } from '../src/api.ts'
import './source-loader.mjs'

const {
  assistantName,
  assistantRequestTimeoutMs,
  describeAssistantError,
  formatRetryWait,
  getActiveRetryUntil,
  loadingMessageForElapsed,
  maxCooldownSeconds,
  maxCountdownDisplaySeconds,
  parseRetryAfterSeconds,
  recordRetryUntil,
  resetActiveRetryUntil,
  retryRemainingSeconds,
  sendAssistantChat,
  waitStageProlongedMs,
  waitStageSlowMs,
} = await import('../src/assistant-api.ts')
const {
  comparisonNotes,
  comparisonNotices,
  comparisonRows,
  spokenAnswer,
} = await import('../src/assistant.tsx')

test('sendAssistantChat enforces bounded timeout and cancels hung requests', async t => {
  assert.ok(assistantRequestTimeoutMs >= 45_000 && assistantRequestTimeoutMs <= 60_000)
  let observedAbort = false
  t.mock.method(globalThis, 'fetch', (_url, init) => new Promise((_resolve, reject) => {
    init.signal.addEventListener('abort', () => {
      observedAbort = true
      reject(init.signal.reason)
    }, { once: true })
  }))

  const caller = new AbortController()
  await assert.rejects(
    sendAssistantChat('Burger öner', [], caller.signal, 25),
    error => error instanceof RequestTimeoutError,
  )
  assert.equal(observedAbort, true)
  assert.equal(caller.signal.aborted, false)
})

test('sendAssistantChat cancels stalled response body on timeout', async t => {
  const stalled = new ReadableStream({ start() {} })
  t.mock.method(globalThis, 'fetch', async () => new Response(stalled, {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  }))
  const caller = new AbortController()
  await assert.rejects(
    sendAssistantChat('Burger öner', [], caller.signal, 25),
    error => error instanceof RequestTimeoutError,
  )
  assert.equal(caller.signal.aborted, false)
})

test('caller cancellation rejects with AbortError instead of RequestTimeoutError', async t => {
  t.mock.method(globalThis, 'fetch', (_url, init) => new Promise((_resolve, reject) => {
    init.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
  }))
  const caller = new AbortController()
  const pending = sendAssistantChat('Burger öner', [], caller.signal, 5_000)
  setTimeout(() => caller.abort(), 15)
  await assert.rejects(pending, { name: 'AbortError' })
  assert.equal(caller.signal.aborted, true)
})

test('describeAssistantError classifies timeout, quota exhaustion, Retry-After, validation, and network errors', () => {
  const timedOut = describeAssistantError(new RequestTimeoutError())
  assert.equal(timedOut.retryable, true)
  assert.equal(timedOut.retryUntil, 0)
  assert.match(timedOut.message, /uzun sürdü/i)

  const quota = describeAssistantError(new ApiError(503, {
    status: 'error',
    error: {
      code: 'assistant_unavailable',
      message: "Mekan Asistanı'nın günlük kullanım kotası doldu. Yarın tekrar deneyebilirsin.",
    },
  }))
  assert.equal(quota.retryable, false)
  assert.equal(quota.retryUntil, 0)
  assert.ok(quota.message.includes(assistantName))
  assert.ok(quota.message.includes('günlük kullanım kotası doldu'))

  const unknownUpstream429 = describeAssistantError(new ApiError(503, {
    status: 'error',
    error: {
      code: 'assistant_unavailable',
      message: 'Mekan Asistanı şu anda yoğun. Biraz sonra tekrar deneyebilirsin.',
    },
  }, '12'))
  assert.equal(unknownUpstream429.retryable, true)
  assert.ok(unknownUpstream429.message.includes(assistantName))
  assert.ok(retryRemainingSeconds(unknownUpstream429.retryUntil) >= 11 && retryRemainingSeconds(unknownUpstream429.retryUntil) <= 12)

  const rateLimited = describeAssistantError(new ApiError(429, {
    status: 'error',
    error: { code: 'rate_limited', message: 'Çok sık istek gönderildi.' },
  }, '7'))
  assert.equal(rateLimited.retryable, true)
  assert.ok(retryRemainingSeconds(rateLimited.retryUntil) >= 6 && retryRemainingSeconds(rateLimited.retryUntil) <= 7)

  const validation = describeAssistantError(new ApiError(422, {
    status: 'error',
    error: { code: 'validation_error', message: 'Mesaj geçersiz.' },
  }))
  assert.equal(validation.retryable, false)
  assert.equal(validation.retryUntil, 0)

  const network = describeAssistantError(new TypeError('Failed to fetch'))
  assert.equal(network.retryable, true)
  assert.equal(network.retryUntil, 0)
})

test('prolonged waiting messages stay neutral and retryRemainingSeconds clamps expired times', () => {
  const initial = loadingMessageForElapsed(0)
  const slow = loadingMessageForElapsed(waitStageSlowMs)
  const prolonged = loadingMessageForElapsed(waitStageProlongedMs)
  assert.notEqual(initial, slow)
  assert.notEqual(slow, prolonged)
  for (const text of [initial, slow, prolonged]) {
    assert.doesNotMatch(text, /sunucu.*(başlat|uyan)/i)
  }
  assert.equal(retryRemainingSeconds(Date.now() - 1000), 0)
  assert.equal(retryRemainingSeconds(Date.now() + 2100), 3)
})

test('Retry-After handles short, long (7200s), HTTP-date, and malformed values without premature retry guidance', () => {
  const now = Date.parse('2027-01-01T00:00:00Z')
  assert.equal(parseRetryAfterSeconds('2', now), 2)
  assert.equal(parseRetryAfterSeconds('45', now), 45)
  assert.equal(parseRetryAfterSeconds('7200', now), 7200)
  assert.equal(parseRetryAfterSeconds('Fri, 01 Jan 2027 00:00:45 GMT', now), 45)
  assert.equal(parseRetryAfterSeconds('Fri, 01 Jan 2027 02:00:00 GMT', now), 7200)
  assert.equal(parseRetryAfterSeconds('Thu, 31 Dec 2026 23:59:00 GMT', now), 0)
  assert.equal(parseRetryAfterSeconds('0', now), 0)
  assert.equal(parseRetryAfterSeconds('-10', now), 0)
  assert.equal(parseRetryAfterSeconds('invalid-date', now), 0)

  const shortWait = describeAssistantError(new ApiError(503, {
    status: 'error',
    error: { code: 'assistant_unavailable', message: 'Mekan Asistanı şu anda yoğun.' },
  }, '45'), now)
  assert.equal(shortWait.retryable, true)
  assert.equal(shortWait.retryUntil, now + 45_000)
  assert.equal(formatRetryWait(45), 'Yeniden göndermek için 45 sn bekle.')

  const longWait = describeAssistantError(new ApiError(503, {
    status: 'error',
    error: { code: 'assistant_unavailable', message: 'Mekan Asistanı şu anda yoğun.' },
  }, '7200'), now)
  assert.equal(longWait.retryable, false)
  assert.equal(longWait.retryUntil, now + 7_200_000)
  assert.ok(7200 > maxCountdownDisplaySeconds)
  assert.equal(formatRetryWait(7200), 'Yaklaşık 2 saat sonra tekrar deneyebilirsin.')

  const malformed = describeAssistantError(new ApiError(503, {
    status: 'error',
    error: { code: 'assistant_unavailable', message: 'Mekan Asistanı şu anda kullanılamıyor.' },
  }, 'not-a-date'), now)
  assert.equal(malformed.retryable, true)
  assert.equal(malformed.retryUntil, 0)

  // Huge valid Retry-After integers must clamp safely instead of overflowing to 0.
  assert.equal(parseRetryAfterSeconds('99999999999999999999999', now), maxCooldownSeconds)
  assert.equal(parseRetryAfterSeconds('9'.repeat(5000), now), maxCooldownSeconds)
  assert.equal(parseRetryAfterSeconds('0000', now), 0)
  const huge = describeAssistantError(new ApiError(503, {
    status: 'error',
    error: { code: 'assistant_unavailable', message: 'Mekan Asistanı şu anda yoğun.' },
  }, '9'.repeat(50)), now)
  assert.equal(huge.retryable, false)
  assert.equal(huge.retryUntil, now + maxCooldownSeconds * 1000)
  assert.equal(formatRetryWait(maxCooldownSeconds), 'Daha sonra tekrar deneyebilirsin.')
})

test('provider cooldown store is monotonic and expires cleanly', t => {
  t.after(() => resetActiveRetryUntil())
  resetActiveRetryUntil()
  const now = 1_000_000
  assert.equal(getActiveRetryUntil(now), 0)
  assert.equal(recordRetryUntil(now + 60_000, now), now + 60_000)
  // A shorter or zero cooldown must never shorten an active longer cooldown.
  assert.equal(recordRetryUntil(0, now + 1000), now + 60_000)
  assert.equal(recordRetryUntil(now + 10_000, now + 1000), now + 60_000)
  // A longer cooldown extends it.
  assert.equal(recordRetryUntil(now + 120_000, now + 1000), now + 120_000)
  // Once elapsed, it clears automatically.
  assert.equal(getActiveRetryUntil(now + 120_000), 0)
})

test('comparison helpers surface appended scope notices without breaking tables, notes, or speech', () => {
  const sources = [
    {
      venue_id: 2,
      name: 'Bronzo Pizza',
      url: '/mekanlar/2',
      rating: 4.5,
      category: 'Pizza',
      district: 'Kadıköy',
      cover_photo_url: null,
      source_type: 'venue_metadata',
      snippet: '',
    },
    {
      venue_id: 7,
      name: "Barto's Burger Place",
      url: '/mekanlar/7',
      rating: 4.5,
      category: 'Hamburger',
      district: 'Üsküdar',
      cover_photo_url: null,
      source_type: 'venue_metadata',
      snippet: '',
    },
  ]
  const baseAnswer = [
    '1. Bronzo Pizza · Tadimetre 4,5/5',
    "2. Barto's Burger Place · Tadimetre 4,5/5",
    'Lezzet 5 / 4,5 (1. mekan önde)',
    'Fiyat 4 / 3,5 (1. mekan önde)',
    'Ortam 4 / 4,5 (2. mekan önde)',
    'Konum 4 / 5 (2. mekan önde)',
  ].join('\n')

  const plainReply = { status: 'success', answer: baseAnswer, applied_filters: [], sources }
  assert.equal(comparisonRows(plainReply)?.length, 5)
  assert.deepEqual(comparisonNotices(plainReply), [])

  const mixedReply = {
    ...plainReply,
    answer: [
      baseAnswer,
      '1. not · “Tek boy ve tek fiyat seçeneği sunuyorlar.”',
      'Çalışma saatlerini yayınlanmış mekan verilerinden doğrulayamıyorum.',
      'Güncel menü fiyatlarını doğrulayamıyorum. Fiyat puanından tutar hesaplayamam.',
      'Çalışma saatlerini yayınlanmış mekan verilerinden doğrulayamıyorum.',
    ].join('\n'),
  }
  assert.equal(comparisonRows(mixedReply)?.length, 5)
  const notes = comparisonNotes(mixedReply)
  assert.equal(notes.length, 1)
  assert.equal(notes[0].source.venue_id, 2)
  assert.equal(notes[0].text, '“Tek boy ve tek fiyat seçeneği sunuyorlar.”')
  assert.deepEqual(comparisonNotices(mixedReply), [
    'Çalışma saatlerini yayınlanmış mekan verilerinden doğrulayamıyorum.',
    'Güncel menü fiyatlarını doğrulayamıyorum. Fiyat puanından tutar hesaplayamam.',
  ])
  const speech = spokenAnswer({ reply: mixedReply, shownVenueIds: [2, 7] })
  assert.match(speech, /Lezzet\./)
  assert.match(speech, /Çalışma saatlerini yayınlanmış mekan verilerinden doğrulayamıyorum\./)
  assert.match(speech, /Güncel menü fiyatlarını doğrulayamıyorum\./)
})
