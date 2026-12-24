import { useCallback, useEffect, useRef, useState } from 'react'

type SpeechResults = ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>
type SpeechSession = {
  lang: string
  continuous: boolean
  interimResults: boolean
  onstart: (() => void) | null
  onaudioend: (() => void) | null
  onresult: ((event: { results: SpeechResults; resultIndex: number }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onnomatch: (() => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

type SpeechConstructor = new () => SpeechSession
type SpeechWindow = Window & {
  SpeechRecognition?: SpeechConstructor
  webkitSpeechRecognition?: SpeechConstructor
}

type VoicePhase = 'idle' | 'starting' | 'listening' | 'processing'

const statusText: Record<Exclude<VoicePhase, 'idle'>, string> = {
  starting: 'Mikrofon açılıyor…',
  listening: 'Dinleniyor…',
  processing: 'Konuşma yazıya çevriliyor…',
}
const privacyHint = 'Tarayıcın sesi tanıma hizmetine gönderebilir.'
const noSpeech = 'Konuşma algılanamadı. Tekrar deneyebilir veya yazabilirsin.'

function speechError(code: string) {
  switch (code) {
    case 'not-allowed':
    case 'service-not-allowed':
    case 'NotAllowedError':
    case 'SecurityError':
      return 'Mikrofona erişilemedi. Tarayıcıdan izin verebilir veya yazabilirsin.'
    case 'audio-capture':
    case 'NotFoundError':
      return 'Mikrofon bulunamadı. Bağlantıyı kontrol edebilir veya yazabilirsin.'
    case 'no-speech':
      return noSpeech
    case 'network':
      return 'Ses tanıma hizmetine ulaşılamadı. Tekrar deneyebilir veya yazabilirsin.'
    case 'language-not-supported':
      return 'Tarayıcın Türkçe ses tanımayı desteklemiyor. Mesajını yazabilirsin.'
    default:
      return 'Sesle yazma tamamlanamadı. Tekrar deneyebilir veya yazabilirsin.'
  }
}

export function useSpeechInput(open: boolean, onTranscript: (text: string) => void) {
  const speechWindow = window as SpeechWindow
  const Recognition = speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition
  const supported = window.isSecureContext && Boolean(Recognition)
  const current = useRef<{ session: SpeechSession; stop(): void } | null>(null)
  const [phase, setPhase] = useState<VoicePhase>('idle')
  const [notice, setNotice] = useState('')

  const abort = useCallback(() => {
    const session = current.current?.session
    current.current = null
    try {
      session?.abort()
    } catch {
      // The browser may have already stopped the session.
    }
  }, [])

  const cancel = useCallback(() => {
    abort()
    setPhase('idle')
    setNotice('')
  }, [abort])

  useEffect(() => {
    if (!open) cancel()
    return abort
  }, [open, abort, cancel])

  function start() {
    if (!open || !supported || !Recognition || current.current) return
    const SpeechRecognition = Recognition
    const segments: string[] = []
    let retriedEmptySession = false
    setNotice('')

    function finish(error?: string) {
      current.current = null
      setPhase('idle')
      const transcript = segments.filter(Boolean).join(' ')
      if (transcript) onTranscript(transcript)
      setNotice(error || (transcript ? 'Metin hazır. Düzenleyip gönderebilirsin.' : noSpeech))
    }

    function listen() {
      setPhase('starting')
      try {
        const session = new SpeechRecognition()
        const offset = segments.length
        let stopping = false
        let noMatch = false
        current.current = {
          session,
          stop() {
            stopping = true
            setPhase('processing')
            try {
              session.stop()
            } catch {
              abort()
              finish(speechError(''))
            }
          },
        }
        session.lang = 'tr-TR'
        session.continuous = true
        session.interimResults = false

        session.onstart = () => {
          if (current.current?.session === session && !stopping) setPhase('listening')
        }
        session.onaudioend = () => {
          if (current.current?.session === session) setPhase('processing')
        }
        session.onresult = ({ results, resultIndex = 0 }) => {
          if (current.current?.session !== session) return
          // Results are cumulative within a session. Replace slots instead of appending snapshots.
          for (let i = resultIndex; i < results.length; i++) {
            const result = results[i]
            if (result.isFinal) segments[offset + i] = result[0].transcript.trim()
          }
        }
        session.onnomatch = () => { noMatch = true }
        session.onerror = ({ error }) => {
          if (current.current?.session === session) finish(speechError(error))
        }
        session.onend = () => {
          if (current.current?.session !== session) return
          current.current = null
          const hasNewText = segments.length > offset
          // Some engines end a continuous session early. Avoid an endless loop on silence.
          if (!stopping && !noMatch && !document.hidden && (hasNewText || !retriedEmptySession)) {
            retriedEmptySession = !hasNewText
            listen()
          } else {
            finish()
          }
        }
        session.start()
      } catch (error) {
        abort()
        finish(speechError(error instanceof Error ? error.name : ''))
      }
    }

    listen()
  }

  function stop() {
    if (phase === 'listening') current.current?.stop()
  }

  return { phase, supported, status: phase === 'idle' ? notice || privacyHint : statusText[phase], start, stop, cancel }
}
