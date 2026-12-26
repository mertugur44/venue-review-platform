import { Fragment, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type MouseEvent } from 'react'
import { assistantName, describeAssistantError, sendAssistantChat, type AssistantReply, type AssistantSource, type AssistantTurn } from './assistant-api'
import { getPlaceReviews } from './api'
import { displayLabel, TadimetreScore } from './components'
import { analytics } from './analytics'
import { Link } from './navigation'
import { useSpeechInput } from './speech-input'
import { useSpeechOutput } from './speech-output'
import './assistant.css'

const welcomeSessionKey = 'tadimetre.assistant.welcome-seen'
const smallScreen = '(width <= 40rem)'
type DisplayTurn = AssistantTurn & { shownVenueIds: number[] }

function isRecommendationExplanation(message: string, reply: AssistantReply) {
  // The API has no intent field. It renders successful explanations with a fixed lead-in.
  if (reply.status === 'success' && (
    reply.answer.startsWith('Şunu not etmişim, o yüzden önerdim.\n') ||
    reply.answer.startsWith('Bu yerleri şu notlarım nedeniyle önerdim.\n')
  )) return true

  // An explanation can fall back to retrieval, and short references may lack the lead-in.
  const question = message.toLocaleLowerCase('tr-TR').replace(/[.?!]+$/, '').trim()
  return /^(?:(?:(?:burayı|orayı|bunu|bu (?:mek[aâ]nı|yeri))\s+)?(?:neden|niye)\s+(?:önerdin|seçtin)|(?:neden|niye)\s+(?:burası|orası|bu (?:mek[aâ]n|yer))|(?:buranın|oranın|bu (?:mek[aâ]nın|yerin))\s+nesi\s+iyi)$/u.test(question)
}

function useAssistantMobile() {
  const [mobile, setMobile] = useState(() => window.matchMedia(smallScreen).matches)

  useEffect(() => {
    const query = window.matchMedia(smallScreen)
    const update = () => setMobile(query.matches)
    query.addEventListener('change', update)
    update()
    return () => query.removeEventListener('change', update)
  }, [])

  return mobile
}

function TaxiIcon() {
  return <span className="assistant-taxi" aria-hidden="true"><span /></span>
}

function dismissOnNavigation(event: MouseEvent<HTMLAnchorElement>, dismiss: () => void) {
  if (event.button === 0 && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey) dismiss()
}

function SourceCard({ source, showSnippet, dismiss }: {
  source: AssistantSource
  showSnippet: boolean
  dismiss: () => void
}) {
  return (
    <li>
      <Link className="assistant-source" href={source.url} aria-label={source.name} onClick={(event) => dismissOnNavigation(event, dismiss)}>
        <div className="assistant-source-heading">
          {source.cover_photo_url && <img className="assistant-source-photo" src={source.cover_photo_url} alt="" loading="lazy" />}
          <div className="assistant-source-info">
            <span className="assistant-source-name">{source.name}</span>
            <p className="assistant-source-meta">{displayLabel(source.district)} · <span>{displayLabel(source.category)}</span></p>
          </div>
          <TadimetreScore value={source.rating} />
        </div>
        {showSnippet && source.snippet && (
          <figure className="assistant-source-quote">
            <blockquote>{source.snippet}</blockquote>
            <figcaption>{source.source_type === 'historical_review' ? 'Önceki değerlendirme' : 'Kısa değerlendirme'}</figcaption>
          </figure>
        )}
      </Link>
    </li>
  )
}

const comparisonDimensions = ['Lezzet', 'Fiyat', 'Ortam', 'Konum']
const comparisonScore = '([1-4](?:,5)?|5|—)'
const comparisonLines = comparisonDimensions.map((label) =>
  new RegExp('^' + label + ' ' + comparisonScore + ' / ' + comparisonScore + ' \\([^)]*\\)$', 'u'),
)

function comparisonRows({ answer, sources }: AssistantReply) {
  if (sources.length !== 2) return null

  // The chat contract serializes comparison dimensions as fixed lines in the answer.
  const lines = answer.split('\n')
  const ratings = sources.map(({ rating }) => String(rating).replace('.', ','))
  if (!sources.every(({ name }, index) => lines[index] === (index + 1) + '. ' + name + ' · Tadimetre ' + ratings[index] + '/5')) return null

  const rows = []
  for (const [index, pattern] of comparisonLines.entries()) {
    const match = pattern.exec(lines[index + 2] ?? '')
    if (!match) return null
    rows.push({ label: comparisonDimensions[index], scores: [match[1], match[2]] })
  }
  rows.push({ label: 'Tadimetre', scores: ratings })
  return rows
}

function ComparisonTable({ rows, sources, dismiss }: {
  rows: NonNullable<ReturnType<typeof comparisonRows>>
  sources: AssistantSource[]
  dismiss: () => void
}) {
  const [left, right] = sources
  const highlightedColumn = left.rating > right.rating ? 2 : right.rating > left.rating ? 3 : undefined

  return (
    <table className="assistant-comparison" aria-label="Mekân puan karşılaştırması" data-highlighted-column={highlightedColumn}>
      <thead>
        <tr>
          <th scope="col">Puan</th>
          {sources.map((source) => (
            <th key={source.venue_id} scope="col">
              <Link href={source.url} onClick={(event) => dismissOnNavigation(event, dismiss)}>{source.name}</Link>
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map(({ label, scores }) => {
          const [left, right] = scores.map((score) => Number(score.replace(',', '.')))
          const winner = left > right ? 0 : right > left ? 1 : -1
          return (
            <tr key={label}>
              <th scope="row">{label}</th>
              {sources.map(({ venue_id }, index) => (
                <td key={venue_id}>{index === winner ? <strong>{scores[index]}</strong> : scores[index]}</td>
              ))}
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function ComparisonEvidence({ source, excerpt, lookupReviewer = false }: {
  source: AssistantSource
  excerpt: string
  lookupReviewer?: boolean
}) {
  const [reviewer, setReviewer] = useState<string | null>(null)
  const { venue_id, url, source_type } = source

  useEffect(() => {
    if (!lookupReviewer || source_type !== 'short_review') return
    const controller = new AbortController()
    getPlaceReviews(venue_id, controller.signal).then(
      ({ reviews }) => {
        if (!controller.signal.aborted) {
          setReviewer(reviews.find(({ detail_path }) => detail_path === url)?.reviewer_label ?? null)
        }
      },
      () => {
        // The excerpt remains readable when reviewer attribution is unavailable.
      },
    )
    return () => controller.abort()
  }, [venue_id, url, source_type, lookupReviewer])

  return (
    <li>
      <figure>
        <figcaption>
          <strong>{source.name}</strong>
          {reviewer && <span>Değerlendiren <b>{reviewer}</b></span>}
        </figcaption>
        <blockquote>{excerpt}</blockquote>
      </figure>
    </li>
  )
}

function comparisonNotes(reply: AssistantReply) {
  const tail = reply.answer.split('\n').slice(2 + comparisonDimensions.length).join('\n')
  const notes = new Map<string, { source: AssistantSource; text: string; lookupReviewer?: boolean }>()
  for (const record of tail.split(/\n(?=\d+\. (?:not · |mekan için ))/u)) {
    // Only read the venue ordinal. The formatted payload has no separate author field.
    const match = /^(\d+)\. not · ([\s\S]+)$/u.exec(record)
    if (!match) continue
    const [, ordinal, text] = match
    const source = reply.sources[Number(ordinal) - 1]
    if (source) notes.set(JSON.stringify([source.venue_id, text]), { source, text })
  }
  for (const source of reply.sources) {
    const snippet = source.snippet.trim()
    const quotedSnippet = `“${snippet}”`
    const alreadyShown = Array.from(notes.values()).some((note) => {
      if (note.source.venue_id !== source.venue_id) return false
      // Match the complete quote in the backend envelope without reading its author.
      return note.text === snippet || note.text === quotedSnippet ||
        (!note.text.startsWith('“') && note.text.endsWith(` · ${quotedSnippet}`))
    })
    if (snippet && !alreadyShown) {
      notes.set(JSON.stringify([source.venue_id, snippet]), { source, text: source.snippet, lookupReviewer: true })
    }
  }
  return [...notes.values()]
}

function spokenAnswer({ reply, shownVenueIds }: Pick<DisplayTurn, 'reply' | 'shownVenueIds'>) {
  const comparison = comparisonRows(reply)
  const lines: string[] = []
  if (comparison) {
    for (const { label, scores } of comparison) {
      const values = scores.map((score, index) => {
        const name = reply.sources[index].name
        return score === '—' ? name + ' için puan yok' : name + ' beş üzerinden ' + score
      })
      lines.push(label + '. ' + values.join(', ') + '.')
    }
    for (const { source, text } of comparisonNotes(reply)) {
      lines.push(source.name + ' için değerlendirme. ' + text)
    }
  } else {
    lines.push(reply.answer)
    const sources = reply.sources.filter(({ venue_id }) => shownVenueIds.includes(venue_id))
    if (reply.sources.length === 0 || sources.length) {
      for (const { label, value } of reply.applied_filters) lines.push(label + ' ' + value + '.')
    }
    for (const source of sources) {
      lines.push(source.name + '. ' + displayLabel(source.district) + ', ' + displayLabel(source.category) +
        '. Tadimetre puanı beş üzerinden ' + String(source.rating).replace('.', ',') + '.')
      if (reply.status === 'retrieval_only' && source.snippet && !reply.answer.includes(source.snippet)) {
        lines.push('Değerlendirme. ' + source.snippet)
      }
    }
  }
  return lines.join(' ')
    .replace(/\[([^\]]+)\]\([^)]+\)/gu, '$1')
    .replace(/(?:[a-z]+:\/\/|www\.|\/mekanlar\/|\b(?:[\p{L}\d-]+\.)+[\p{L}]{2,}\/?)\S*/giu, ' ')
    .replace(/\b([1-5](?:[.,]5)?)\s*\/\s*5\b/gu, 'beş üzerinden $1')
    .replace(/\s+/gu, ' ').trim()
}

function Answer({ reply, shownVenueIds, dismiss }: {
  reply: AssistantReply
  shownVenueIds: number[]
  dismiss: () => void
}) {
  const comparison = comparisonRows(reply)
  if (comparison) {
    const evidence = comparisonNotes(reply).map(({ source, text, lookupReviewer }) => (
      <ComparisonEvidence key={JSON.stringify([source.venue_id, text])} source={source} excerpt={text} lookupReviewer={lookupReviewer} />
    ))

    return (
      <div className="assistant-answer">
        <ComparisonTable rows={comparison} sources={reply.sources} dismiss={dismiss} />
        {evidence.length > 0 && <ul className="assistant-comparison-notes" aria-label="Karşılaştırma notları">{evidence}</ul>}
      </div>
    )
  }

  const sources = reply.sources.filter(({ venue_id }) => shownVenueIds.includes(venue_id))
  return (
    <div className="assistant-answer">
      <p className="assistant-message">{reply.answer}</p>
      {reply.applied_filters.length > 0 && (reply.sources.length === 0 || sources.length > 0) && (
        <ul className="assistant-filters" aria-label="Uygulanan filtreler">
          {reply.applied_filters.map(({ type, label, value }) => <li key={type}><strong>{label}</strong> · {value}</li>)}
        </ul>
      )}
      {sources.length > 0 && (
        <ul className="assistant-sources" aria-label="Yanıta dayanak olan mekanlar">
          {sources.map((source) => <SourceCard key={source.venue_id} source={source} showSnippet={reply.status === 'retrieval_only'} dismiss={dismiss} />)}
        </ul>
      )}
    </div>
  )
}

export function Assistant({ isHome }: { isHome: boolean }) {
  const mobile = useAssistantMobile()
  const [view, setView] = useState<'closed' | 'welcome' | 'chat'>('closed')
  const welcome = view === 'welcome' && isHome
  const open = welcome || view === 'chat'
  const modal = welcome || mobile
  const welcomeSeen = useRef(false)
  const [draft, setDraft] = useState('')
  const dictated = useRef(false)
  const readNext = useRef(false)
  const output = useSpeechOutput(open)
  const voice = useSpeechInput(open, (text) => {
    dictated.current = true
    setDraft((current) => current + (current && !/\s$/.test(current) ? ' ' : '') + text)
  })
  const voiceActive = voice.phase !== 'idle'
  const microphone = useRef<HTMLButtonElement>(null)
  const [turns, setTurns] = useState<DisplayTurn[]>([])
  const [pending, setPending] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [retryUntil, setRetryUntil] = useState(0)
  const request = useRef<AbortController | null>(null)
  const launcher = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDialogElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const closeButton = useRef<HTMLButtonElement>(null)
  const restoreLauncherFocus = useRef(false)
  const sending = pending !== null
  const intro = welcome && !sending && turns.length === 0 && !error
  const canSend = !sending && !retryUntil && !voiceActive && draft.trim().length > 0

  useEffect(() => () => request.current?.abort(), [])

  useEffect(() => {
    if (!open) readNext.current = false
    if (!readNext.current || sending) return
    readNext.current = false
    const last = turns.at(-1)
    if (last && output.autoRead) output.play(turns.length - 1, spokenAnswer(last))
  }, [open, sending, turns, output.autoRead, output.play])

  useEffect(() => {
    if (!isHome) {
      setView((current) => current === 'welcome' ? 'closed' : current)
      return
    }
    if (welcomeSeen.current) return
    welcomeSeen.current = true
    try {
      if (sessionStorage.getItem(welcomeSessionKey)) return
      sessionStorage.setItem(welcomeSessionKey, '1')
    } catch {
      // The mounted assistant still remembers the welcome if storage is blocked.
    }
    setView((current) => current === 'closed' ? 'welcome' : current)
  }, [isHome])

  useLayoutEffect(() => {
    const dialog = panel.current
    if (!open || !dialog) {
      if (restoreLauncherFocus.current) launcher.current?.focus({ preventScroll: true })
      restoreLauncherFocus.current = false
      return
    }

    if (modal && !dialog.open) dialog.showModal()
    // Leave the mobile keyboard closed until the visitor taps the message field.
    const focusTarget = welcome && mobile ? closeButton.current : input.current
    focusTarget?.focus({ preventScroll: true })

    return () => {
      if (modal && dialog.open) dialog.close()
    }
  }, [open, modal, mobile, welcome])

  useLayoutEffect(() => {
    const dialog = panel.current
    const viewport = window.visualViewport
    if (!open || !mobile || !dialog || !viewport) return

    const fitViewport = () => {
      dialog.style.setProperty('--assistant-viewport-height', viewport.height + 'px')
      dialog.style.setProperty('--assistant-viewport-top', viewport.offsetTop + 'px')
      const bottom = document.documentElement.clientHeight - viewport.height - viewport.offsetTop
      dialog.style.setProperty('--assistant-viewport-bottom', Math.max(0, bottom) + 'px')
    }
    fitViewport()
    viewport.addEventListener('resize', fitViewport)
    viewport.addEventListener('scroll', fitViewport)
    return () => {
      viewport.removeEventListener('resize', fitViewport)
      viewport.removeEventListener('scroll', fitViewport)
    }
  }, [open, mobile, welcome])

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [open, turns, pending, error])

  useEffect(() => {
    if (!retryUntil) return
    const release = () => {
      const remaining = retryUntil - Date.now()
      if (remaining <= 0) setRetryUntil(0)
      else timer = window.setTimeout(release, Math.min(remaining, 2_147_483_647))
    }
    let timer: number | undefined
    release()
    return () => window.clearTimeout(timer)
  }, [retryUntil])

  function dismiss(restoreFocus = true) {
    readNext.current = false
    output.stop()
    voice.cancel()
    restoreLauncherFocus.current = restoreFocus
    setView('closed')
  }

  function reset() {
    readNext.current = false
    dictated.current = false
    output.stop()
    voice.cancel()
    request.current?.abort()
    request.current = null
    setTurns([])
    setPending(null)
    setDraft('')
    setError(null)
    input.current?.focus()
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const message = draft.trim()
    if (!message || request.current || voiceActive || retryUntil > Date.now()) return

    const wasDictated = dictated.current
    readNext.current = wasDictated && output.autoRead && output.supported
    dictated.current = false
    output.stop()
    voice.cancel()
    analytics.track('assistant_question')
    const controller = new AbortController()
    request.current = controller
    setPending(message)
    setDraft('')
    setError(null)
    try {
      const reply = await sendAssistantChat(message, turns, controller.signal)
      if (controller.signal.aborted) return
      if (comparisonRows(reply)) analytics.track('venue_compare')
      setTurns((current) => {
        const previousSources = current.at(-1)?.reply.sources ?? []
        const explainedIds = previousSources.length && isRecommendationExplanation(message, reply)
          ? new Set(previousSources.map(({ venue_id }) => venue_id))
          : undefined
        const shownVenueIds = reply.sources.map(({ venue_id }) => venue_id)
          .filter((id) => !explainedIds?.has(id))
        return [...current, { message, reply, shownVenueIds }]
      })
    } catch (failure) {
      if (controller.signal.aborted) return
      readNext.current = false
      dictated.current = wasDictated
      setDraft(draft)
      const problem = describeAssistantError(failure)
      setError(problem.message)
      setRetryUntil(problem.retryUntil)
    } finally {
      if (request.current === controller) {
        request.current = null
        setPending(null)
      }
    }
  }

  return (
    <div className="assistant-widget">
      {!open && (
        <button
          ref={launcher}
          className="ui-button assistant-launcher"
          type="button"
          aria-haspopup="dialog"
          aria-expanded={false}
          onClick={() => setView('chat')}
        >
          <TaxiIcon />
          {assistantName}
        </button>
      )}
      {open && (
        <dialog
          key={welcome ? 'welcome' : modal ? 'mobile' : 'desktop'}
          ref={panel}
          className={'assistant-panel' + (welcome ? ' assistant-panel--welcome' : '') + (intro ? ' assistant-panel--intro' : '')}
          open={modal ? undefined : true}
          aria-labelledby="assistant-title"
          aria-describedby={intro ? 'assistant-welcome-question' : undefined}
          onCancel={(event) => {
            event.preventDefault()
            dismiss()
          }}
          onKeyDown={(event) => {
            if (!modal && event.key === 'Escape') {
              event.preventDefault()
              dismiss()
            }
          }}
        >
          <div className="assistant-header">
            <h2>
              <TaxiIcon />
              <span>
                <span id="assistant-title">{assistantName}</span>
                {welcome && <span className="assistant-identity">Yapay zekâ asistanı</span>}
              </span>
            </h2>
            <div className="assistant-actions">
              {(turns.length > 0 || sending) && <button className="ui-button" type="button" onClick={reset}>Yeni sohbet</button>}
              <button ref={closeButton} className="ui-button assistant-close" type="button" aria-label="Sohbeti kapat" onClick={() => dismiss()}>×</button>
            </div>
          </div>
          <div className={intro ? 'assistant-intro' : 'assistant-log'} ref={log}>
            {intro ? (
              <>
                <p className="assistant-greeting">Selam, ben Mert 👋</p>
                <h3 id="assistant-welcome-question">Nasıl bir yer arıyorsun?</h3>
                <p className="assistant-intro-description">Gittiğim yerlerden sana öneriler sunabilirim.</p>
              </>
            ) : (
              <div className="assistant-thread" role="log" aria-label="Sohbet geçmişi">
                {turns.length === 0 && !sending && !error && (
                  <p className="assistant-message">
                    <strong className="assistant-greeting">Selam, ben Mert 👋</strong>
                    <span className="assistant-question">Nasıl bir yer arıyorsun?</span>
                    Gittiğim yerlerden sana öneriler sunabilirim.
                  </p>
                )}
                {turns.map(({ message, reply, shownVenueIds }, index) => (
                  <Fragment key={index}>
                    <p className="assistant-message assistant-message--user">{message}</p>
                    <Answer reply={reply} shownVenueIds={shownVenueIds} dismiss={() => dismiss(false)} />
                    {output.supported && (
                      <button
                        type="button"
                        className="ui-button assistant-listen"
                        data-active={output.reading === index}
                        disabled={voiceActive}
                        onClick={() => {
                          if (output.reading === index) output.stop()
                          else output.play(index, spokenAnswer({ reply, shownVenueIds }))
                        }}
                      >
                        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          {output.reading === index ? <rect x="6" y="6" width="12" height="12" rx="2" /> : (
                            <path d="M3 9h4l5-4v14l-5-4H3zM16 9a5 5 0 0 1 0 6m3-9a9 9 0 0 1 0 12" />
                          )}
                        </svg>
                        {output.reading === index ? 'Durdur' : 'Dinle'}
                      </button>
                    )}
                  </Fragment>
                ))}
                {pending && <p className="assistant-message assistant-message--user">{pending}</p>}
              </div>
            )}
            <div role="status">
              {sending && (
                <p className="assistant-loading">
                  <span className="assistant-loading-indicator" aria-hidden="true"><span /><span /><span /></span>
                  Değerlendirmelerimde arıyorum…
                </p>
              )}
            </div>
            {error && <p className="assistant-error" role="alert">{error}{retryUntil > 0 && ' Yeniden göndermek için biraz bekle.'}</p>}
          </div>
          <form className="assistant-compose ui-fields" onSubmit={submit}>
            <textarea
              ref={input}
              aria-label="Mesajın"
              placeholder={intro && !mobile ? 'Örn. Sakin bir akşam yemeği' : 'Mesajın…'}
              rows={1}
              readOnly={sending}
              value={draft}
              onChange={(event) => {
                const text = event.currentTarget.value
                const edit = event.nativeEvent as InputEvent
                if (!text.trim() || (edit.data && edit.data === text && draft !== text)) dictated.current = false
                setDraft(text)
              }}
              onKeyDown={(event) => {
                if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
                event.preventDefault()
                if (canSend) event.currentTarget.form?.requestSubmit()
              }}
            />
            {voice.supported && (
              <button
                ref={microphone}
                className="ui-button assistant-mic"
                type="button"
                aria-label={voice.phase === 'listening' ? 'Dinlemeyi durdur' : 'Sesle yaz'}
                aria-describedby="assistant-voice-status"
                data-active={voiceActive}
                aria-disabled={voice.phase === 'starting' || voice.phase === 'processing'}
                disabled={sending}
                onClick={() => {
                  if (voice.phase === 'listening') voice.stop()
                  else if (voice.phase === 'idle') {
                    output.stop()
                    voice.start()
                  }
                }}
              >
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
                  {voice.phase === 'listening' ? <rect x="7" y="7" width="10" height="10" rx="2" /> : (
                    <>
                      <rect x="9" y="3" width="6" height="12" rx="3" />
                      <path d="M5 11v1a7 7 0 0 0 14 0v-1m-7 8v3m-3 0h6" />
                    </>
                  )}
                </svg>
              </button>
            )}
            <button className="ui-button ui-button--primary assistant-send" type="submit" aria-label="Gönder" disabled={!canSend}>
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
                <path d="M12 19V5m-6 6 6-6 6 6" />
              </svg>
            </button>
            {voice.supported && output.supported && !voiceActive && (
              <button
                type="button"
                className="ui-button assistant-auto-read"
                role="switch"
                aria-checked={output.autoRead}
                aria-label="Mikrofonla gönderilen soruların yanıtlarını otomatik oku"
                onClick={() => {
                  if (output.autoRead) readNext.current = false
                  output.toggleAutoRead()
                }}
              >Otomatik oku</button>
            )}
            {(voice.supported || output.privacy || output.error) && (
              <div className="assistant-voice-feedback">
                {voice.supported && <p id="assistant-voice-status" role="status">{voice.status}</p>}
                {(output.privacy || output.error) && (
                  <p className="assistant-speech-notice" role="status">{output.error || output.privacy}</p>
                )}
                {voiceActive && (
                  <button className="ui-button" type="button" onClick={() => {
                    voice.cancel()
                    microphone.current?.focus({ preventScroll: true })
                  }}>İptal</button>
                )}
              </div>
            )}
          </form>
        </dialog>
      )}
    </div>
  )
}
