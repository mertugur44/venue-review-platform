import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import {
  adminError, adminPageSize, deleteAdminPlace, getAdminPlace,
  getAdminEditors, getAdminPlaces, getVenueAccess, loginAdmin, logoutAdmin, reviewAdminPlace, sessionExpiredEvent,
  type AdminPlace, type ReviewAction, type VenueAccess,
} from './admin-api'
import { AdminEditor } from './admin-editor'
import { EditorDirectory } from './admin-editors'
import { ApiError, maxApiInteger } from './api'
import { PhotoFrame, StatusPanel, TadimetreScore, TadimetreWordmark, VisitDate } from './components'
import { Link, navigate } from './navigation'
import { PlaceDetail, useRequest } from './pages'
import './admin.css'

const placesPath = '/admin/places'
const loginPath = '/admin/login'
const editorsPath = '/admin/editors'
const statusLabels = { draft: 'Taslak', pending_review: 'İncelemede', published: 'Yayında' } as const
const reviewLabels = {
  submit: 'İncelemeye Gönder',
  approve: 'Onayla ve Yayınla',
  reject: 'Taslağa Geri Gönder',
} as const
const noEditorAccounts = async () => []
const placeRoute = /^\/admin\/places\/([1-9]\d*)\/(edit|preview)$/

function loginUrl(pathname: string, search: string) {
  return `${loginPath}?${new URLSearchParams({ next: pathname + search })}`
}

function afterLogin(search: string) {
  const next = new URLSearchParams(search).get('next') ?? ''
  const path = next.split('?')[0]
  return path === editorsPath || path === placesPath || path === `${placesPath}/new` || placeRoute.test(path) ? next : placesPath
}

function LoginPage({ search }: { search: string }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      await loginAdmin(String(fields.get('username')).trim(), String(fields.get('password')))
      navigate(afterLogin(search), true)
    } catch (failure) {
      const fallback = failure instanceof ApiError && failure.status === 401
        ? 'Kullanıcı adı veya şifre hatalı.'
        : 'Giriş yapılamadı. Yerel admin ayarlarını ve bağlantıyı kontrol edin.'
      setError(adminError(failure, fallback))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="admin-login-screen">
      <form className="admin-width admin-login admin-panel ui-fields" method="post" onSubmit={submit} aria-labelledby="admin-login-title">
        <TadimetreWordmark />
        <h1 id="admin-login-title">Admin girişi</h1>
        <fieldset className="admin-stack" disabled={busy}>
          <label>Kullanıcı adı<input name="username" autoComplete="username" maxLength={120} required /></label>
          <label>Şifre<input name="password" type="password" autoComplete="current-password" maxLength={512} required /></label>
          {error && <p className="admin-error" role="alert">{error}</p>}
          <button className="ui-button ui-button--primary" type="submit">{busy ? 'Giriş yapılıyor…' : 'Giriş yap'}</button>
        </fieldset>
      </form>
    </main>
  )
}

function AdminHeader({ role, managingEditors }: { role: VenueAccess['role']; managingEditors: boolean }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function signOut() {
    setBusy(true)
    setError('')
    try {
      await logoutAdmin()
      navigate(loginPath, true)
    } catch {
      setError('Çıkış yapılamadı. Tekrar deneyin.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <header className="admin-header">
      <div className="admin-width admin-header-inner">
        <TadimetreWordmark href={placesPath} />
        <nav className="admin-nav" aria-label="Admin menüsü">
          <Link className="ui-button ui-button--compact" href={placesPath} aria-current={!managingEditors ? 'true' : undefined}>
            {role === 'admin' ? 'Mekanlar' : 'Mekanlarım'}
          </Link>
          {role === 'admin' && <Link className="ui-button ui-button--compact" href={editorsPath}
            aria-current={managingEditors ? 'page' : undefined}>Editör Yönetimi</Link>}
        </nav>
        <button className="ui-button ui-button--secondary" type="button" disabled={busy} onClick={signOut}>Çıkış yap</button>
      </div>
      {error && <p className="admin-width admin-error" role="alert">{error}</p>}
    </header>
  )
}

function AdminFrame({ children, role, managingEditors = false }: {
  children: ReactNode
  role: VenueAccess['role']
  managingEditors?: boolean
}) {
  return <><AdminHeader role={role} managingEditors={managingEditors} /><main className="admin-width admin-main">{children}</main></>
}

function RequestProblem({ error, retry, fallback }: { error: unknown; retry: () => void; fallback: string }) {
  return (
    <StatusPanel error>
      <p>{adminError(error, fallback)}</p>
      <button className="ui-button ui-button--secondary" type="button" onClick={retry}>Tekrar dene</button>
    </StatusPanel>
  )
}

function StatusLabel({ status }: { status: AdminPlace['status'] }) {
  return <span className={`admin-status admin-status-${status}`}>{statusLabels[status]}</span>
}

function useEditorAccounts(role: VenueAccess['role']) {
  const { state } = useRequest(role === 'admin' ? getAdminEditors : noEditorAccounts)
  return state.status === 'success' ? state.data : undefined
}

function PlaceAudit({ place, accounts }: { place: AdminPlace; accounts: ReturnType<typeof useEditorAccounts> }) {
  function label(id: number | null) {
    if (id === null) return '—'
    return accounts?.find((editor) => editor.id === id)?.display_name ?? (accounts ? 'Hesap #' + id : '—')
  }

  return (
    <dl className="admin-audit">
      <div><dt>Ekleyen</dt><dd>{label(place.created_by)}</dd></div>
      <div><dt>Son düzenleyen</dt><dd>{label(place.updated_by)}</dd></div>
    </dl>
  )
}

function listPath(offset: number) {
  return offset > 0 ? `${placesPath}?offset=${offset}` : placesPath
}

function AdminPlaceCard({ place, editor, accounts, busy, removing, onDelete, onReview }: {
  place: AdminPlace
  editor: boolean
  accounts: ReturnType<typeof useEditorAccounts>
  busy: boolean
  removing: boolean
  onDelete: (place: AdminPlace) => void
  onReview: (place: AdminPlace, action: ReviewAction) => void
}) {
  const readOnly = editor && place.status !== 'draft'
  const actions: ReviewAction[] = editor
    ? (readOnly ? [] : ['submit'])
    : (place.status === 'pending_review' ? ['approve', 'reject'] : [])
  const titleId = `admin-place-${place.id}`
  const Heading = editor ? 'h3' : 'h2'
  const placePath = `${placesPath}/${place.id}`
  return (
    <article className="admin-place-card" aria-labelledby={titleId}>
      <PhotoFrame photo={place.photos[0]} />
      <div className="admin-place-info">
        <div className="admin-place-meta">
          <p className="category">{place.category}</p>
          <StatusLabel status={place.status} />
        </div>
        <Heading id={titleId}>{place.name}</Heading>
        <p className="location">{[place.district, place.city].filter(Boolean).join(' / ')}</p>
        {place.overall_rating === null ? (
          <p className="admin-score-empty">Puan girilmemiş</p>
        ) : <TadimetreScore value={place.overall_rating} />}
        <dl className="admin-place-visit">
          <dt>Son ziyaret</dt>
          <dd>{place.last_visit_date ? (
            <VisitDate date={place.last_visit_date} compact />
          ) : '—'}</dd>
        </dl>
        {editor ? readOnly && <p className="admin-help">Salt okunur</p> : <PlaceAudit place={place} accounts={accounts} />}
      </div>
      <div className="admin-place-actions">
        {!readOnly && <Link className="ui-button ui-button--secondary ui-button--compact" href={`${placePath}/edit`}>Düzenle</Link>}
        <Link className="ui-button ui-button--compact" href={`${placePath}/preview`}>Önizle</Link>
        {!editor && <button className="ui-button ui-button--destructive ui-button--compact" type="button"
          disabled={busy} onClick={() => onDelete(place)}>
          {removing ? 'Siliniyor…' : 'Sil'}
        </button>}
      </div>
      {actions.length > 0 && <div className="admin-place-actions">
        {actions.map((action) => (
          <button key={action} type="button" disabled={busy} onClick={() => onReview(place, action)}
            className={'ui-button ui-button--compact ' + (action === 'reject' ? 'ui-button--secondary' : 'ui-button--primary')}>
            {reviewLabels[action]}
          </button>
        ))}
      </div>}
    </article>
  )
}

function PlacesList({ offset, role }: { offset: number; role: VenueAccess['role'] }) {
  const editor = role === 'editor'
  const accounts = useEditorAccounts(role)
  const [load] = useState(() => (signal: AbortSignal) => getAdminPlaces(offset, signal))
  const { state, retry } = useRequest(load)
  const [deleting, setDeleting] = useState<number>()
  const [reviewing, setReviewing] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const places = state.status === 'success' ? state.data.items.slice(0, adminPageSize) : []

  async function review(place: AdminPlace, action: ReviewAction) {
    setReviewing(true)
    setError('')
    setNotice('')
    try {
      const updated = await reviewAdminPlace(place, action)
      setNotice(updated.name + ' · ' + statusLabels[updated.status])
      retry()
    } catch (failure) {
      setError(action === 'approve' && failure instanceof ApiError && failure.status === 422
        ? 'Yayınlamak için mekanın zorunlu alanlarını doldurun.'
        : adminError(failure, 'Mekanın durumu güncellenemedi. Tekrar deneyin.'))
    } finally {
      setReviewing(false)
    }
  }

  function cards(items: AdminPlace[]) {
    return (
      <div className="admin-place-grid">
        {items.map((place) => (
          <AdminPlaceCard key={place.id} place={place} editor={editor} accounts={accounts}
            busy={reviewing || deleting !== undefined} removing={deleting === place.id}
            onDelete={remove} onReview={review} />
        ))}
      </div>
    )
  }

  async function remove(place: AdminPlace) {
    if (!window.confirm(`“${place.name}” adlı mekanı ve fotoğraflarını kalıcı olarak silmek istiyor musunuz?`)) return
    setDeleting(place.id)
    setError('')
    setNotice('')
    try {
      await deleteAdminPlace(place.id)
      if (places.length === 1 && offset > 0) navigate(listPath(offset - adminPageSize), true)
      else retry()
    } catch (failure) {
      setError(adminError(failure, 'Mekan silinemedi. Tekrar deneyin.'))
    } finally {
      setDeleting(undefined)
    }
  }

  return (
    <>
      <div className="admin-heading">
        <h1>{editor ? 'Editör çalışma alanı' : 'Mekanlar'}</h1>
        <Link className="ui-button ui-button--primary" href={`${placesPath}/new`}>Yeni Mekan Ekle</Link>
      </div>
      {error && <p className="admin-error" role="alert">{error}</p>}
      {notice && <div className="admin-heading" role="status">{notice}</div>}
      {state.status === 'loading' && <StatusPanel>Mekanlar yükleniyor…</StatusPanel>}
      {state.status === 'error' && <RequestProblem error={state.error} retry={retry} fallback="Mekanlar yüklenemedi." />}
      {state.status === 'success' && (editor ? (
        <div className="admin-stack">
          {(['draft', 'pending_review'] as const).map((status) => {
            const items = places.filter((place) => place.status === status)
            return (
              <section className="admin-stack" key={status} aria-labelledby={'editor-' + status}>
                <h2 id={'editor-' + status}>{status === 'draft' ? 'Taslaklar' : statusLabels[status]}</h2>
                {items.length ? cards(items) : <StatusPanel>Bu sayfada {status === 'draft' ? 'taslak' : 'incelemede olan'} mekan yok.</StatusPanel>}
              </section>
            )
          })}
        </div>
      ) : places.length ? cards(places)
        : <StatusPanel>{offset ? 'Bu sayfada mekan yok.' : 'Henüz mekan eklenmedi.'}</StatusPanel>)}
      {state.status === 'success' && <nav className="pagination" aria-label="Admin liste sayfaları">
        {offset > 0 && <Link href={listPath(offset - adminPageSize)}>← Önceki</Link>}
        {state.data.items.length > adminPageSize && offset + adminPageSize <= maxApiInteger &&
          <Link href={listPath(offset + adminPageSize)}>Sonraki →</Link>}
      </nav>}
    </>
  )
}

function ExistingPlace({ id, preview, access }: { id: number; preview: boolean; access: VenueAccess }) {
  const accounts = useEditorAccounts(access.role)
  const [load] = useState(() => (signal: AbortSignal) => getAdminPlace(id, signal))
  const { state, retry } = useRequest(load)
  if (state.status === 'loading') return <StatusPanel>Mekan yükleniyor…</StatusPanel>
  if (state.status === 'error') return <RequestProblem error={state.error} retry={retry} fallback="Mekan yüklenemedi." />
  const place = state.data
  const readOnly = access.role === 'editor' && place.status !== 'draft'
  const allowPublication = place.status !== 'draft' || place.created_by === null ||
    (accounts !== undefined && !accounts.some((account) => account.id === place.created_by))
  if (!preview && !readOnly) return <AdminEditor place={place} access={access} allowPublication={allowPublication} />
  return (
    <div className="admin-preview">
      <div className="admin-preview-tools">
        <Link className="ui-button ui-button--compact" href={placesPath}>← Mekanlara dön</Link>
        <div className="admin-preview-actions">
          <StatusLabel status={place.status} />
          {!readOnly && <Link className="ui-button ui-button--secondary" href={`${placesPath}/${id}/edit`}>Düzenle</Link>}
          {place.status === 'published' && <Link className="ui-button" href={`/mekanlar/${id}`} target="_blank" rel="noreferrer">
            Yayındaki sayfayı aç
          </Link>}
        </div>
      </div>
      {readOnly && <p className="admin-help admin-heading">Bu mekan incelemedeyken düzenlenemez.</p>}
      {access.role === 'admin' && <div className="admin-heading"><PlaceAudit place={place} accounts={accounts} /></div>}
      <PlaceDetail place={place} titleAside={place.overall_rating === null ? null : <TadimetreScore value={place.overall_rating} />} />
    </div>
  )
}

function EditorsPage() {
  const { state, retry } = useRequest(getAdminEditors)

  return (
    <AdminFrame role="admin" managingEditors>
      <div className="admin-heading"><h1>Editör Yönetimi</h1></div>
      {state.status === 'loading' && <StatusPanel>Editör hesapları yükleniyor…</StatusPanel>}
      {state.status === 'error' && (
        state.error instanceof ApiError && state.error.status === 403
          ? <StatusPanel error>Editör hesaplarını yalnızca yöneticiler yönetebilir.</StatusPanel>
          : <RequestProblem error={state.error} retry={retry} fallback="Editör hesapları yüklenemedi." />
      )}
      {state.status === 'success' && <EditorDirectory initialEditors={state.data} />}
    </AdminFrame>
  )
}

function ProtectedPage({ pathname, search }: { pathname: string; search: string }) {
  const { state, retry } = useRequest(getVenueAccess)
  const expired = state.status === 'error' && state.error instanceof ApiError && state.error.status === 401

  useEffect(() => {
    const redirect = () => navigate(loginUrl(pathname, window.location.search), true)
    if (expired) redirect()
    window.addEventListener(sessionExpiredEvent, redirect)
    return () => window.removeEventListener(sessionExpiredEvent, redirect)
  }, [expired, pathname])

  useEffect(() => {
    if (state.status === 'success' && pathname === '/admin') navigate(placesPath, true)
  }, [state.status, pathname])

  if (expired || state.status === 'loading' || (pathname === '/admin' && state.status === 'success')) {
    return <main className="admin-width admin-main"><StatusPanel>Oturum kontrol ediliyor…</StatusPanel></main>
  }
  if (state.status === 'error') {
    return <main className="admin-width admin-main">
      <RequestProblem error={state.error} retry={retry} fallback="Oturum kontrol edilemedi." />
    </main>
  }
  const access = state.data
  if (pathname === editorsPath) return access.role === 'admin' ? <EditorsPage /> : (
    <AdminFrame role="editor"><StatusPanel error>Editör hesaplarını yalnızca yöneticiler yönetebilir.</StatusPanel></AdminFrame>
  )
  if (pathname === placesPath) {
    const raw = new URLSearchParams(search).get('offset') ?? ''
    const offset = /^\d+$/.test(raw) && Number(raw) <= maxApiInteger
      ? Math.floor(Number(raw) / adminPageSize) * adminPageSize : 0
    return <AdminFrame role={access.role}><PlacesList key={offset} offset={offset} role={access.role} /></AdminFrame>
  }
  if (pathname === `${placesPath}/new`) return <AdminFrame role={access.role}><AdminEditor access={access} /></AdminFrame>
  const match = placeRoute.exec(pathname)
  if (match && Number(match[1]) <= maxApiInteger) {
    return <AdminFrame role={access.role}><ExistingPlace id={Number(match[1])} preview={match[2] === 'preview'} access={access} /></AdminFrame>
  }
  return <AdminFrame role={access.role}><StatusPanel><h1>Sayfa bulunamadı</h1><Link href={placesPath}>Mekanlara dön</Link></StatusPanel></AdminFrame>
}

export default function AdminApp({ pathname, search }: { pathname: string; search: string }) {
  useEffect(() => {
    const title = pathname === loginPath ? 'Admin girişi' : pathname === editorsPath ? 'Editör Yönetimi' : 'Mekan Yönetimi'
    document.title = title + ' · Tadimetre'
  }, [pathname])
  return (
    <div className="admin-shell">
      {pathname === loginPath ? <LoginPage search={search} /> : <ProtectedPage key={pathname} pathname={pathname} search={search} />}
    </div>
  )
}
