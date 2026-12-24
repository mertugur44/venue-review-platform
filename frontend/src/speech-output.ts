import { useCallback, useEffect, useRef, useState } from 'react'

const preferenceKey = 'tadimetre.assistant.auto-read'
const playbackError = 'Seslendirme başlatılamadı. Dinle düğmesiyle tekrar deneyebilirsin.'

function readPreference() {
  try {
    return localStorage.getItem(preferenceKey) === 'on'
  } catch {
    return false
  }
}

function preferredVoice() {
  try {
    const voices = window.speechSynthesis.getVoices().filter(voice => /^tr(?:[-_]|$)/i.test(voice.lang))
    return voices.find(voice => voice.localService) ?? voices[0] ?? null
  } catch {
    return null
  }
}

export function useSpeechOutput(open: boolean) {
  const synth = window.speechSynthesis
  const supported = typeof window.SpeechSynthesisUtterance === 'function' &&
    typeof synth?.speak === 'function' && typeof synth.cancel === 'function' && typeof synth.getVoices === 'function'
  const [autoRead, setAutoRead] = useState(readPreference)
  const [voice, setVoice] = useState(() => supported ? preferredVoice() : null)
  const [reading, setReading] = useState<number | null>(null)
  const [error, setError] = useState('')
  const current = useRef<SpeechSynthesisUtterance | null>(null)

  const stop = useCallback(() => {
    if (current.current) {
      current.current = null
      window.speechSynthesis.cancel()
    }
    setReading(null)
    setError('')
  }, [])

  useEffect(() => {
    if (!supported || !open) return
    const refresh = () => setVoice(preferredVoice())
    refresh()
    synth.addEventListener?.('voiceschanged', refresh)
    return () => {
      synth.removeEventListener?.('voiceschanged', refresh)
      stop()
    }
  }, [open, supported, stop, synth])

  function toggleAutoRead() {
    const next = !autoRead
    setAutoRead(next)
    if (!next) stop()
    try {
      localStorage.setItem(preferenceKey, next ? 'on' : 'off')
    } catch {
      // The preference still applies to this visit when storage is blocked.
    }
  }

  const play = useCallback((index: number, text: string) => {
    if (!supported || !open || !text) return
    stop()
    try {
      const utterance = new SpeechSynthesisUtterance(text)
      utterance.lang = 'tr-TR'
      utterance.voice = preferredVoice()
      setVoice(utterance.voice)
      current.current = utterance
      setReading(index)
      const finish = (failed: boolean) => {
        if (current.current !== utterance) return
        current.current = null
        setReading(null)
        if (failed) setError(playbackError)
      }
      utterance.onend = () => finish(false)
      utterance.onerror = () => finish(true)
      window.speechSynthesis.speak(utterance)
    } catch {
      current.current = null
      setReading(null)
      setError(playbackError)
    }
  }, [open, supported, stop, synth])

  const activeVoice = current.current ? current.current.voice : voice
  const privacy = !supported || activeVoice?.localService ? '' : activeVoice
    ? 'Bu ses için yanıt metni uzak bir ses hizmetine gönderilebilir.'
    : 'Tarayıcın yanıt metnini uzak bir ses hizmetine gönderebilir.'

  return { supported, autoRead, toggleAutoRead, reading, play, stop, privacy, error }
}
