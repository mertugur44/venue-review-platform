import { Fragment, useEffect, useRef, useState, type FormEvent } from 'react'
import { assistantName, describeAssistantError, sendAssistantChat, type AssistantReply, type AssistantSource, type AssistantTurn } from './assistant-api'
import { displayLabel, TadimetreScore } from './components'
import { Link } from './navigation'
import './assistant.css'

const wideScreen = '(width > 64rem)'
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

function useAssistantViewport() {
  const [viewport, setViewport] = useState(() => ({
    wide: window.matchMedia(wideScreen).matches,
    mobile: window.matchMedia(smallScreen).matches,
  }))

  useEffect(() => {
    const wide = window.matchMedia(wideScreen)
    const mobile = window.matchMedia(smallScreen)
    const update = () => setViewport({ wide: wide.matches, mobile: mobile.matches })
    wide.addEventListener('change', update)
    mobile.addEventListener('change', update)
    return () => {
      wide.removeEventListener('change', update)
      mobile.removeEventListener('change', update)
    }
  }, [])

  return viewport
}

function TaxiIcon() {
  return <span className="assistant-taxi" aria-hidden="true"><span /></span>
}

function SourceCard({ source, showSnippet, dismiss }: {
  source: AssistantSource
  showSnippet: boolean
  dismiss: () => void
}) {
  return (
    <li>
      <Link className="assistant-source" href={source.url} aria-label={source.name} onClick={(event) => {
        if (event.button === 0 && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey) dismiss()
      }}>
        <div className="assistant-source-heading">
          {source.cover_photo_url && <img className="assistant-source-photo" src={source.cover_photo_url} alt="" loading="lazy" />}
          <div>
            <span className="assistant-source-name">{source.name}</span>
            <p className="assistant-source-meta">{displayLabel(source.district)} · {displayLabel(source.category)}</p>
            <TadimetreScore value={source.rating} />
          </div>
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

function Answer({ reply, shownVenueIds, dismiss }: {
  reply: AssistantReply
  shownVenueIds: number[]
  dismiss: () => void
}) {
  const sources = reply.sources.filter(({ venue_id }) => shownVenueIds.includes(venue_id))
  return (
    <div className="assistant-answer">
      <p className="assistant-message">{reply.answer}</p>
      {reply.applied_filters.length > 0 && (reply.sources.length === 0 || sources.length > 0) && (
        <ul className="assistant-filters" aria-label="Uygulanan filtreler">
          {reply.applied_filters.map(({ type, label, value }) => <li key={type}>{label} · {value}</li>)}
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

export function Assistant() {
  const { wide, mobile } = useAssistantViewport()
  const [preference, setPreference] = useState<boolean | null>(null)
  const open = preference ?? wide
  const [draft, setDraft] = useState('')
  const [turns, setTurns] = useState<DisplayTurn[]>([])
  const [pending, setPending] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [retryUntil, setRetryUntil] = useState(0)
  const request = useRef<AbortController | null>(null)
  const launcher = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDialogElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const nextFocus = useRef<'input' | 'launcher' | null>(null)
  const sending = pending !== null
  const canSend = !sending && !retryUntil && draft.trim().length > 0

  useEffect(() => () => request.current?.abort(), [])

  useEffect(() => {
    const dialog = panel.current
    if (open && mobile && dialog && !dialog.open) dialog.showModal()
    if (nextFocus.current === 'input' && open) input.current?.focus({ preventScroll: true })
    if (nextFocus.current === 'launcher' && !open) launcher.current?.focus({ preventScroll: true })
    nextFocus.current = null
    return () => {
      if (open && mobile && dialog?.open) dialog.close()
    }
  }, [open, mobile])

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
    if (restoreFocus) nextFocus.current = 'launcher'
    setPreference(false)
  }

  function reset() {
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
    if (!message || request.current || retryUntil > Date.now()) return

    const controller = new AbortController()
    request.current = controller
    setPending(message)
    setError(null)
    try {
      const reply = await sendAssistantChat(message, turns, controller.signal)
      if (controller.signal.aborted) return
      setTurns((current) => {
        const previousSources = current.at(-1)?.reply.sources ?? []
        const explainedIds = previousSources.length && isRecommendationExplanation(message, reply)
          ? new Set(previousSources.map(({ venue_id }) => venue_id))
          : undefined
        const shownVenueIds = reply.sources.map(({ venue_id }) => venue_id)
          .filter((id) => !explainedIds?.has(id))
        return [...current, { message, reply, shownVenueIds }]
      })
      setDraft('')
    } catch (failure) {
      if (controller.signal.aborted) return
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
          onClick={() => {
            nextFocus.current = 'input'
            setPreference(true)
          }}
        >
          <TaxiIcon />
          {assistantName}
        </button>
      )}
      {open && (
        <dialog
          key={mobile ? 'mobile' : 'desktop'}
          ref={panel}
          className="assistant-panel"
          open={!mobile}
          aria-labelledby="assistant-title"
          onCancel={(event) => {
            event.preventDefault()
            dismiss()
          }}
          onKeyDown={(event) => {
            if (!mobile && event.key === 'Escape') {
              event.preventDefault()
              dismiss()
            }
          }}
        >
          <div className="assistant-header">
            <h2 id="assistant-title"><TaxiIcon />{assistantName}</h2>
            <div className="assistant-actions">
              {(turns.length > 0 || sending) && <button className="ui-button" type="button" onClick={reset}>Yeni sohbet</button>}
              <button className="ui-button assistant-close" type="button" aria-label="Sohbeti kapat" onClick={() => dismiss()}>×</button>
            </div>
          </div>
          <div className="assistant-log" ref={log}>
            <div className="assistant-thread" role="log" aria-label="Sohbet geçmişi">
              <p className="assistant-message">
                <strong>Selam, ben Mert 👋</strong><br />
                Gittiğim ve değerlendirdiğim yerlerden sana öneriler sunabilirim. Nasıl bir yer arıyorsun?
              </p>
              {turns.map(({ message, reply, shownVenueIds }, index) => (
                <Fragment key={index}>
                  <p className="assistant-message assistant-message--user">{message}</p>
                  <Answer reply={reply} shownVenueIds={shownVenueIds} dismiss={() => dismiss(false)} />
                </Fragment>
              ))}
              {pending && <p className="assistant-message assistant-message--user">{pending}</p>}
            </div>
            <div role="status">{sending && <p className="assistant-message assistant-loading">Değerlendirmelerimde arıyorum…</p>}</div>
            {error && <p className="assistant-error" role="alert">{error}{retryUntil > 0 && ' Yeniden göndermek için biraz bekle.'}</p>}
          </div>
          <form className="assistant-compose ui-fields" onSubmit={submit}>
            <textarea
              ref={input}
              aria-label="Mesajın"
              placeholder="Örn. Sessiz, temiz ve ferah bir yer arıyorum."
              rows={2}
              readOnly={sending}
              value={draft}
              onChange={(event) => setDraft(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
                event.preventDefault()
                if (canSend) event.currentTarget.form?.requestSubmit()
              }}
            />
            <button className="ui-button ui-button--primary assistant-send" type="submit" disabled={!canSend}>Gönder</button>
          </form>
        </dialog>
      )}
    </div>
  )
}
