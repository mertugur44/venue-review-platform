import { useCallback, useEffect, useRef, useState } from 'react'

type SpeechResults = ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>
type SpeechSession = {
  lang: string
  continuous: boolean
  interimResults: boolean
  onstart: (() => void) | null
  onaudioend: (() => void) | null
  onresult: ((event: { results: SpeechResults }) => void) | null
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
  const current = useRef<SpeechSession | null>(null)
  const [phase, setPhase] = useState<VoicePhase>('idle')
  const [notice, setNotice] = useState('')

  const abort = useCallback(() => {
    const session = current.current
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
    setNotice('')
    setPhase('starting')
    try {
      const session = new Recognition()
      current.current = session
      session.lang = 'tr-TR'
      session.continuous = false
      session.interimResults = false

      let transcript = ''
      let failure = ''
      session.onstart = () => {
        if (current.current === session) setPhase('listening')
      }
      session.onaudioend = () => {
        if (current.current === session) setPhase('processing')
      }
      session.onresult = ({ results }) => {
        if (current.current !== session) return
        transcript = Array.from(results)
          .filter(result => result.isFinal)
          .map(result => result[0].transcript.trim())
          .filter(Boolean)
          .join(' ')
      }
      session.onnomatch = () => {
        failure = noSpeech
      }
      session.onerror = ({ error }) => {
        if (current.current !== session) return
        current.current = null
        setPhase('idle')
        setNotice(speechError(error))
      }
      session.onend = () => {
        if (current.current !== session) return
        current.current = null
        setPhase('idle')
        if (transcript && !failure) {
          onTranscript(transcript)
          setNotice('Metin hazır. Düzenleyip gönderebilirsin.')
        } else {
          setNotice(failure || noSpeech)
        }
      }
      session.start()
    } catch (error) {
      abort()
      setPhase('idle')
      setNotice(speechError(error instanceof Error ? error.name : ''))
    }
  }

  function stop() {
    if (phase !== 'listening' || !current.current) return
    setPhase('processing')
    try {
      current.current.stop()
    } catch {
      abort()
      setPhase('idle')
      setNotice(speechError(''))
    }
  }

  return { phase, supported, status: phase === 'idle' ? notice || privacyHint : statusText[phase], start, stop, cancel }
}
