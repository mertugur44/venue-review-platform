import { useState, type FormEvent } from 'react'
import { createAdminEditor, setAdminEditorStatus, type EditorAccount } from './admin-api'
import { ApiError } from './api'

const createdDate = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'medium', timeZone: 'Europe/Istanbul' })

export function EditorDirectory({ initialEditors }: { initialEditors: EditorAccount[] }) {
  const [editors, setEditors] = useState(initialEditors)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<{ text: string; error?: boolean } | null>(null)

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const fields = new FormData(form)
    const name = String(fields.get('display_name')).trim()
    if (!name) {
      setFeedback({ text: 'Görünen adı girin.', error: true })
      form.querySelector<HTMLInputElement>('[name="display_name"]')?.focus()
      return
    }
    setBusy(true)
    setFeedback(null)
    try {
      const editor = await createAdminEditor(name, String(fields.get('email')).trim(), String(fields.get('password')))
      setEditors((current) => [...current, editor])
      form.reset()
      setFeedback({ text: editor.display_name + ' için editör hesabı oluşturuldu.' })
    } catch (failure) {
      setFeedback({
        error: true,
        text: failure instanceof ApiError && failure.status === 409
          ? 'Bu e-posta adresi zaten kullanılıyor.'
          : 'Editör hesabı oluşturulamadı. Bilgileri kontrol edip tekrar deneyin.',
      })
    } finally {
      setBusy(false)
    }
  }

  async function toggle(editor: EditorAccount) {
    if (busy) return
    setBusy(true)
    setFeedback(null)
    try {
      const updated = await setAdminEditorStatus(editor.id, !editor.is_active)
      setEditors((current) => current.map((item) => item.id === updated.id ? updated : item))
      const message = updated.is_active ? ' etkinleştirildi. Editör yeniden giriş yapabilir.'
        : ' devre dışı bırakıldı. Açık oturumları sonlandırıldı.'
      setFeedback({ text: updated.display_name + message })
    } catch {
      setFeedback({ text: 'Editörün durumu güncellenemedi. Tekrar deneyin.', error: true })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="admin-stack">
      <form className="admin-panel admin-stack admin-editor-create ui-fields" method="post" onSubmit={create} aria-labelledby="new-editor-title">
        <h2 id="new-editor-title">Yeni editör</h2>
        <fieldset className="admin-fields" disabled={busy} aria-label="Yeni editör bilgileri">
          <label>Görünen ad<input name="display_name" autoComplete="off" maxLength={120} required /></label>
          <label>E-posta<input name="email" type="email" autoComplete="off" maxLength={120} required /></label>
          <div className="admin-field">
            <label>
              Şifre
              <input name="password" type="password" autoComplete="new-password" minLength={12} maxLength={512}
                aria-describedby="editor-password-help" required />
            </label>
            <span className="admin-help" id="editor-password-help">En az 12 karakter.</span>
          </div>
          <div className="admin-save admin-full">
            <button type="submit" className="ui-button ui-button--primary">Editör oluştur</button>
          </div>
        </fieldset>
      </form>

      {feedback && <p className={feedback.error ? 'admin-error' : 'admin-panel'} role={feedback.error ? 'alert' : 'status'}>{feedback.text}</p>}

      <section className="admin-panel admin-stack" aria-labelledby="editor-accounts-title">
        <h2 id="editor-accounts-title">Editör hesapları</h2>
        {!editors.length && <p className="admin-help">Henüz editör hesabı yok.</p>}
        {!!editors.length && (
          <ul className="admin-stack admin-editor-accounts" role="list">
            {editors.map((editor) => (
              <li key={editor.id} className="admin-editor-account">
                <div>
                  <h3>{editor.display_name}</h3>
                  <p>{editor.email}</p>
                  <p className="admin-help">Oluşturulma: <time dateTime={editor.created_at}>{createdDate.format(new Date(editor.created_at))}</time></p>
                </div>
                <div className="admin-editor-account-actions">
                  <span className={'admin-status ' + (editor.is_active ? 'admin-status-published' : 'admin-status-draft')}>
                    {editor.is_active ? 'Aktif' : 'Pasif'}
                  </span>
                  <button type="button" className={'ui-button ' + (editor.is_active ? 'ui-button--destructive' : 'ui-button--secondary')}
                    disabled={busy} onClick={() => toggle(editor)}>
                    {editor.is_active ? 'Devre dışı bırak' : 'Etkinleştir'}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
