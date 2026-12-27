import { useEffect, useRef, useState } from 'react'
import { analytics, type AnalyticsConsent } from './analytics'
import { Link } from './navigation'
import { privacySeo, useSeo } from './seo'

export function useCookiePreferences() {
  const [consent, setConsent] = useState<AnalyticsConsent>(null)
  const [editing, setEditing] = useState(false)
  const panel = useRef<HTMLElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    setConsent(analytics.getConsent())
    return analytics.subscribe(() => setConsent(analytics.getConsent()))
  }, [])
  useEffect(() => {
    if (editing) panel.current?.focus()
  }, [editing])

  function choose(next: NonNullable<AnalyticsConsent>) {
    analytics.setConsent(next)
    setConsent(next)
    setEditing(false)
    if (editing) trigger.current?.focus()
  }

  return {
    banner: analytics.enabled && (consent === null || editing) && (
      <section ref={panel} className="site-width cookie-notice" tabIndex={-1} aria-labelledby="cookie-title">
        <div className="cookie-notice-content">
          <div>
            <h2 id="cookie-title">Analitik çerezler</h2>
            <p>İzin verirseniz Tadimetre’nin nasıl kullanıldığını Google Analytics ile ölçeriz. <Link className="text-link" href="/gizlilik">Ayrıntılar</Link></p>
          </div>
          <div className="cookie-actions">
            <button type="button" className="ui-button ui-button--secondary" onClick={() => choose('granted')}>Kabul et</button>
            <button type="button" className="ui-button ui-button--secondary" onClick={() => choose('denied')}>Reddet</button>
          </div>
        </div>
      </section>
    ),
    footer: (
      <footer className="site-width public-footer">
        <Link className="text-link" href="/gizlilik">Gizlilik ve çerezler</Link>
        {analytics.enabled && (
          <button ref={trigger} type="button" className="ui-button" aria-expanded={consent === null || editing}
            onClick={() => {
              if (editing) panel.current?.focus()
              else setEditing(true)
            }}>Çerez tercihleri</button>
        )}
      </footer>
    ),
  }
}

export function PrivacyPage() {
  useSeo(privacySeo)
  const stream = import.meta.env.VITE_GA_MEASUREMENT_ID?.trim().slice(2)
  const sessionCookie = 'tadimetre_ga_' + (stream || '<akış kimliği>')

  return (
    <article className="privacy-page" aria-labelledby="privacy-title">
      <h1 id="privacy-title">Gizlilik ve çerezler</h1>
      <p>Tadimetre bireysel bir projedir. Veri sorumlusu <strong>Mert Uğur</strong>. İletişim için <a className="text-link" href="mailto:tadimetre@gmail.com">tadimetre@gmail.com</a> adresine yazabilirsiniz.</p>

      <h2>Analitik ölçüm ve onay</h2>
      <p>Çerez bildiriminde <strong>Kabul et</strong> seçeneğini seçerseniz Tadimetre’nin kullanımını anlamak için Google Analytics 4 çalışır. Ziyaret edilen sayfa türleri, mekân detaylarının açılması, filtre kullanımı, asistana soru gönderilmesi ve karşılaştırma görüntülenmesi ölçülür. Ölçümde tarayıcı tanımlayıcısı ve ekran boyutu gibi teknik bilgiler, yönlendiren dış sitenin alan adı ve onaylı kampanya etiketleri de kullanılabilir.</p>
      <p>Soru ve arama metinleri, mekân adları, hesap bilgileri ve diğer URL parametreleri analitik ölçüme dahil edilmez. GA4’ün Geliştirilmiş Ölçüm ve Kullanıcı Tarafından Sağlanan Veriler özellikleri kapalıdır. Ölçüm verileri analitik hizmeti için Google’a iletilir ve yurt dışında işlenebilir.</p>
      <p><strong>Reddet</strong> seçeneğiyle ölçümü kapalı tutabilirsiniz. Tercihiniz tarayıcıda saklanır. Sayfanın altındaki <strong>Çerez tercihleri</strong> bölümünden onayınızı geri çektiğinizde yeni ölçüm gönderimleri durur ve analitik çerezler silinir.</p>

      <h2>Çerezler ve saklama süreleri</h2>
      <p>Google Analytics, Tadimetre alan adında iki birinci taraf çerez kullanır. Google’ın bu çerezler için varsayılan süresi iki yıldır. Tarayıcınız daha kısa bir süre uygulayabilir.</p>
      <ul>
        <li><code>tadimetre_ga</code> tarayıcıları birbirinden ayırt etmeye yarar.</li>
        <li><code>{sessionCookie}</code> oturum durumunu saklar.</li>
      </ul>
      <p>GA4’te kullanıcı ve olay verileri için ayarlanan saklama süresi <strong>2 ay</strong>. Yeni etkinlik, kullanıcı verisinin saklama süresini yeniden başlatmaz.</p>

      <h2>KVKK kapsamındaki haklarınız</h2>
      <p>6698 sayılı Kişisel Verilerin Korunması Kanunu’nun 11. maddesi uyarınca aşağıdaki haklarınızı veri sorumlusuna başvurarak kullanabilirsiniz.</p>
      <ul>
        <li>Kişisel verilerinizin işlenip işlenmediğini öğrenmek ve işlenmişse bilgi almak.</li>
        <li>Verilerinizin hangi amaçla işlendiğini ve bu amaca uygun kullanılıp kullanılmadığını öğrenmek.</li>
        <li>Verilerinizin yurt içinde veya yurt dışında aktarıldığı üçüncü kişileri öğrenmek.</li>
        <li>Eksik veya yanlış verilerin düzeltilmesini, kanuni şartlar oluştuğunda silinmesini veya yok edilmesini ve bu işlemlerin verilerin aktarıldığı taraflara bildirilmesini istemek.</li>
        <li>Yalnızca otomatik analiz sonucunda aleyhinize çıkan bir sonuca itiraz etmek.</li>
        <li>Verilerinizin hukuka aykırı işlenmesi nedeniyle uğradığınız zararın giderilmesini istemek.</li>
      </ul>
      <p>Haklarınızı kullanmak için başvuru yolları hakkında <a className="text-link" href="mailto:tadimetre@gmail.com">tadimetre@gmail.com</a> adresinden bilgi alabilirsiniz.</p>
    </article>
  )
}
