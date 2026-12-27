# Tadimetre test paketi denetimi

**27 Aralık 2026 · main b5fbe88 · qa/test-suite-audit**

Bu belge ilk denetimi kaydeder. [Onay sonrası uygulama ve güncel ölçümler](uygulama.md) ile [güncel vaka dökümü](vakalar-sonrasi.csv) ayrı tutuldu. Aşağıdaki sayılar ve satır numaraları b5fbe88’e aittir.

Tam koşuda **664/664** vaka geçti. Yayın yetkisi, özel verilerin gizliliği, çoklu değerlendirme, geçmiş verilerin taşınması, önbellek ve GA4 rızası için güçlü koruma var. Önemli bir açık yeniden üretildi. İki indeksleme testi, başarılı olduklarında bile veritabanında mekan kayıtları bırakıyor. En büyük hız kazanımı için aday, iş akışı testlerindeki tekrar eden hesap hazırlığı. Öncelik, bu iki alanı ayrı değişikliklerle ele almak.

[664 vaka ve süreleri](vakalar.csv) · [Dosya, dal ve süre dökümü](olcumler.md) · [AI/RAG incelemesi](ai-rag.md) · [Proje raporu, CV ve ATS](envanter.md)

## Ölçülen başlangıç durumu

| Koşu | Geçti | Atlandı | Araç süresi | Duvar süresi |
|---|---:|---:|---:|---:|
| Backend, PostgreSQL + Redis | 642 | 0 | 51,82 sn | 55,30 sn |
| Backend, aynı servisler, sıra karışık (4242) | 642 | 0 | 56,58 sn | 59,55 sn |
| Backend, coverage.py + cProfile | 642 | 0 | 67,52 sn | 73,56 sn |
| Backend, varsayılan pytest | 96 | 546 | 4,58 sn | 7,25 sn |
| Frontend, npm test | 22 | 0 | 362,92 ms | 5,29 sn |
| Frontend, derleme sonrası V8 ölçümü | 22 | 0 | 383,38 ms | — |

Başarısız vaka yok. Backend duvar süreleri Docker süreci ve günlük yazımını, frontend duvar süresi TypeScript kontrolü, istemci ve SSR derlemesi, ön işleme ve Node testlerini kapsar. Ölçümler tekil koşulardır. CI süresi, dağıtım süresi ve ortalama hız için ayrı ölçüm gerekir. İlk frontend koşusunda iki Vite derlemesi 214 ve 164 ms sürdü. Vaka süreleri toplamı 171,53 ms. Farkın tamamını tek bir derleme adımına atfetmek mümkün değil.

### Kapsam ve test türleri

- 18 Python dosyasında 227 test işlevi var. 79 parametrik işlevle toplam 642 vaka toplanıyor. Ayrı AI/RAG grubu 5 dosya, 155 işlev ve 501 vaka. Diğer 13 dosyada 72 işlev ve 141 vaka var. İş akışı ve çoklu değerlendirme içindeki indeksleme kontrolleri kendi dosyalarında sayıldı. Güvenlik dosyasındaki 3 asistan kota testi de güvenlik grubunda.
- 543 vaka gerçek PostgreSQL kullanıyor. 3 vaka gerçek Redis kullanıyor. 35 vaka dış servis fixture’ı olmadan ASGI üzerinden HTTP davranışını sınar. Kalan 61 yerel vaka birim, adaptör ve hizmet düzeyinde kontroller içerir. Örneğin 7 saf puanlama vakası ve 2 doğrudan yanıt oluşturma vakası var. Gruplama, gereken en ağır bağımlılığa göre yapılmıştır.
- 9 işlev adında migration geçiyor. Ayrıca özel fotoğraf sırası, paylaşılan mekan ve yakınlaştırma için geri alma korumaları var. Alembic, gerçek PostgreSQL şeması ve kritik eski verilerle çalışıyor. Boş şemada yükseltme, koşu sonrası alembic check, downgrade base ve tekrar upgrade head başarılıydı. CI’daki üretim imajı derlemesi bu ölçüme dahil değil.
- Frontend’de 4 GA4 davranış testi, 3 istemci SEO testi, 10 gerçek yerel HTTP/SSR testi ve 5 statik çıktı testi var. Node HTTP sunucusunun upstream’i test sunucusu. Statik sayfalar ve VM’deki ön yükleme betiği ayrı sınanıyor.
- Regresyon, katmanları kesen bir amaç. Eski puan biçimi, bayat düzenleme, yanlış veri görünürlüğü, etiketler, hata durumları ve eski kayıtlar için örnekler var. Depoda otomatik tarayıcı uçtan uca paketi veya gerçek frontend–FastAPI–veritabanı zincirini birleştiren test bulunmadı. Önceki sürümdeki manuel HTTP doğrulaması [statik sürüm kaydında](../static-release-verification.md).

| Python kapsamı | Çalışan satır | Çalışan dal |
|---|---:|---:|
| app/ toplamı | 3.819/4.083 · %93,53 | 1.176/1.372 · %85,71 |
| app/assistant ve app/rag | 2.519/2.711 · %92,92 | 892/1.050 · %84,95 |
| Diğer app/ modülleri | 1.300/1.372 · %94,75 | 284/322 · %88,20 |

Kapsam, tam koşuda yürütülen kaynak dosyalarına göre hesaplandı. Alembic dosyaları, testler, değerlendirme araçları ve ayrı süreçler kapsam dışında. Satırların yürütülmesi, doğru sonucun doğrulandığını tek başına göstermez. Örneğin editör modülünde tüm satırlar çalışsa da eşzamanlı hesap oluşturma sınanmıyor.

Node V8 raporunda yalnızca server.mjs, src/api.ts ve src/analytics.ts göründü. Bu üç dosyada satır %85,12, dal %82,28, işlev %65,96. api.ts işlev kapsamı %18,18. React bileşenleri, derlenmiş SSR ve veri URL’sinden yüklenen SEO modülü bu ölçümde yok. Tüm frontend için oran çıkarılamaz.

## P0 · Doğrulanmış izolasyon açığı

[İndeksleme testleri](../../backend/tests/test_rag_backfill.py) gerçek commit yaparak ayrı bağlantıların birbirini görmesini doğruluyor. 165. satırdaki test iki mekan oluşturuyor. 252. satırdaki test bir mekan oluşturup API üzerinden siliyor. Normal [fixture](../../backend/tests/conftest.py) dış transaction ve savepoint kullanırken bu iki test doğrudan engine ile çalışıyor. Temizlik yalnızca Place kayıtlarını hedefliyor. Bağımsız Venue kayıtları kalıyor.

| Deney | places | venues | Diğer iş verileri |
|---|---:|---:|---|
| Üç tam koşu sonrası | 0 | 9 | users, reviews, photos, review_chunks, visits, ratings, embedding_jobs boş |
| Yeni, boş qa_isolation veritabanında yalnızca iki test | 0 | 3 | İki test de geçti, 0,58 sn |

İkinci deneyde İndekslenebilir mekan, Güncel isim ve Otomatik indeks adları birer kez kaldı. İlk deneyde her biri üç kez bulundu. Redis DBSIZE sonucu 0. Benzersiz Redis anahtar önekleri ve temizlik bu koşuda işledi. Kalıntı, tekrar kullanılan test veritabanında görünmez veri birikimine ve sonraki sorguların kirlenmesine neden olabilir. Bu deney üretimde veri kaybı göstermez.

**Onay sonrası öneri.** İki test için geçici, migration uygulanmış veritabanı veya işçi başına yalıtılmış şema kullan. Alternatif olarak oluşturulan venue kimliklerini silme öncesinde kaydet ve yalnızca testin kendi kayıtlarını finally içinde temizle. Ayrı bağlantıları, gerçek commit ve watcher PID kontrolünü koru. İki kez art arda çalıştırıldığında ilgili tablo sayıları başlangıç değerlerine dönmeli. Hata yolunda da aynı kontrol yapılmalı. AI worktree’siyle koordinasyon gerekiyor.

Normal fixture test başına dış transaction açıyor, Session işlemleri create_savepoint ile sınırlandırılıyor ve test sonunda rollback yapılıyor. Migration testleri şemayı değiştiriyor. Küresel oturum sözlükleri, giriş denemeleri, thumbnail LRU ve uygulama override’ları işçi içinde paylaşılabiliyor. Tek karıştırılmış koşu sıra bağımlılığına karşı sınırlı kanıt sağlar. Paralel koşuya geçmeden önce ayrı veritabanı, Redis öneki ve dosya dizini kullan. test_security.py:27 içindeki doğrudan clear işlemlerini, diğer testlerdeki gibi monkeypatch ile geçici koleksiyonlara taşı. Testler arası oturum ve önbellek temizliğini doğrula. PG sequence değerlerinin artması tek başına veri sızıntısı sayılmaz.

## P1 · Süre ve verimlilik

Profil koşusunda pytest aşamaları 17,684 sn hazırlık, 45,561 sn test, 0,440 sn temizlik olmak üzere 63,684 sn tuttu. AI/RAG dosyaları 22,588 sn, diğer backend dosyaları 41,096 sn. Toplamlar yuvarlama öncesindeki sürelerden hesaplandı. Ölçüm araçlarının ek yükü var. Aşağıdaki süreler iç içe geçer.

| İşlem | Ölçüm | Öneri |
|---|---|---|
| Gerçek parola türetme | 148 scrypt çağrısı, 22,03 sn öz süre. hash_password 71 çağrı, 11,08 sn kümülatif | Hesap oluşturma ve giriş testlerinde gerçek maliyeti koru. İş akışlarında test hesabının sabit, yalnızca testte kullanılan hash’ini bir kez hazırla. |
| actors fixture’ı | 15 hazırlık, 14,19 sn. Her seferinde 3 hesap + 3 giriş. İlk koşuda en yavaş 30 aşamanın 14’ü hazırlıktı, toplam 14,14 sn | İhtiyaç kadar hesap aç. Yalnızca thumbnail testinde tek admin yeterli. 15 testin 9’unda ikinci editör kullanılmıyor. Oturumları test başına yenile. |
| Alembic | 31 downgrade 5,01 sn, 18 upgrade 3,09 sn kümülatif | Geçiş ve kayıp engellerini koru. Ayrı migration işinde ölç. Özellikle test_venue_display_controls:35 ve :79 içindeki iki ayrı migration amacını belirginleştir. |
| Redis pencere süresi | 1,05 sn sabit bekleme, test 1,07 sn | Gerçek TTL ve kota testini koru. Diğer zaman sınırlarını kontrollü saatle sınamayı değerlendir. |
| Fotoğraf | 1200×1600 PNG, gerçek WebP ve varyantlar. Thumbnail test çağrısı 0,52 sn, hazırlığı 0,92 sn | Boyut dönüşümü ve önbelleği koru. Önce gereksiz aktörleri kaldır. |
| Frontend | 5,29 sn npm test, 0,363 sn test koşucusu | Geliştirmede ilgili Node dosyalarını çalıştır. Statik çıktı değiştiğinde yeniden derle. PR’da tam komutu kullan. |

Grafik ve kod incelemesi aynı yolu gösteriyor. test_venue_workflow:27 içindeki actors, test_account_auth:27 içindeki create_user ve login yardımcılarını kullanıyor. test_multi_review ve test_public_seo aynı fixture’ı içe aktarıyor. Giriş akışı gerektirmeyen testlerde geçerli oturum hazırlama seçeneğini ancak gerçek giriş üzerinden çalışan temsilî yetki testleri korunduktan sonra değerlendir. Değişiklik öncesi ve sonrası aynı ortamda üçer koşunun medyanı, scrypt çağrı sayısı, başarılı senaryolar ve dal farkını karşılaştır. Tahmini tasarrufu gerçekleşmiş kazanç olarak kaydetme.

## Test kararları ve temizlik planı

227 Python işlev gövdesini konum bilgisi hariç AST düzeyinde karşılaştırdım. Birebir aynı gövde yok. Her işlevde assert veya pytest.raises/fail bulunuyor. 72 işlevde monkeypatch kullanımı var. Ortam ayarı, saat, ağ dublörü ve gerçek işlevi saran gözlemci farklı amaçlara hizmet ediyor. Aşağıdaki kararlar davranışın hangi değişikliği yakalayabildiğine dayanıyor. Dosya adlarında test_ öneki kısaltıldı.

| Alan | Karar | Gerekçe ve korunacak davranış |
|---|---|---|
| account_auth:50–104, editor_management:20–118, admin_panel:52–83 | Koru | Hesap ve ortam önceliği, rol ayrımı, eşit hata yanıtı, çerez bayrakları, CSRF, çıkış, kota, yeniden etkinleştirme sonrası eski oturum, gizli alanlar. Doğrudan SQL ile pasifleştirme ve API üzerinden sürüm iptali ayrı yollar. |
| places:44–58, security:9–61, health:8, db:7 | Koru, yardımcıları birleştir | Bearer ayrımı, kapalı varsayılan, güvenlik başlıkları, 422 sonrası 429 ve bağlantı zaman aşımı ayrı sözleşmeler. Health kendi ASGI istemcisini kuruyor. request_api fixture’ına taşı, 200 ve gövdeyi koru. db testi gerçek sürücü seçeneklerini ağ öncesi yakalıyor. |
| admin_panel:96–234, venue_workflow:97–227, multi_review:46–110,195 | Ortak kurulum | Taslak, gönderim, onay, ret, tekrar gönderim ve fotoğraf görünürlüğü tekrarlanıyor. Ortak yükleme ve yayın yardımcıları çıkar. Tek değerlendirme, ikinci yorum, yetkisiz editör, yönetici, legacy ve bearer ayrımlarını koru. 428/409 ve dosya kalıntısı kontrolleri kritik. |
| venue_workflow:53–94, multi_review:33, places:119–167 | Koru | Özel alanların sızmaması, boş ad, Türkçe normalizasyon, şube ayrımı, kategori eşleme, eski kategori, arama ve sayfalama. Kategori sıralamasını yalnızca ürün sözleşmesiyse tam listeyle sabitle. |
| places:64–116 | İyileştir | Silme öncesi fotoğrafları geri ekleyen PATCH sonucu kontrol edilmiyor. Başarısız olsa bile son SQL’de sıfır fotoğraf çıkabilir. Önce 200 ve beklenen fotoğraf sayısını, sonra silme ve sıfır satırı doğrula. |
| places:211–290 ve venue_scores:30–100 | Birleştir, sınırları koru | Geçerli puan testinde ikinci POST yerine ilk kaydı farklı bir başlangıç puanından PATCH et. 3,5→3,5 gibi etkisiz güncellemelerden kaçın. 4 ve 4.0 farklı JSON gösterimleri. Ham sayı yuvarlaması, bool, null, metin, DB constraint ve yarım puan ayrı riskler. |
| places:267, venue_scores:52 | Gereksiz kurulumu kaldır | Ham JSON için üç POST vakasında başlangıç kaydı kullanılmıyor. Yalnız PATCH için oluştur. Geçersiz boyutta PATCH sonrası kalıcı değerleri tekrar oku. Aynı hata konumunu ve API sözleşmesini koru. |
| venue_scores:34 | İyileştir | 1, 2,5, 3,5, 4 ortalaması 2,75 ve yuvarlanan sonuç 3. Bir örnek dört ağırlığın eşitliğini kanıtlamıyor. Aynı değerleri boyutlar arasında döndür ve eşikten uzak ikinci örnek ekle. |
| places:206 ve venue_display_controls:29–76 | Birleştir | 2026-02-30 ve 2026-02-29 benzer takvim geçersizliği. Bir tarihin POST testini ortak matrise taşı, alan konumu kontrolünü koru. Artık yıl, yıl/ay/gün hassasiyeti, tür, sınırlar ve fotoğraf sırası farklı davranışlar. |
| place_migration, account_auth:104, venue_scores:102, venue_display_controls:79, venue_workflow:238, multi_review:120–193 | Koru | Şema geçişi, eski kimlik, fotoğraf sırası, puan, içerik, yazar, yetki ve geri alınamaz veri kaybı. Hata metninin tamamı yerine SQLSTATE, kısıt adı veya ayırt edici mesaj ve değişmeden kalan veri kullan. |
| photo_storage:25–81, public_seo:12–son | Koru, güçlendir | Supabase dublörü URL, başlık ve gövde aktarımını sınar. Sahte GET’in b'webp' döndürmesi gerçek WebP doğrulaması sağlamıyor. Gönderilen baytları Pillow ile aç. Yerel çakışma testinde ikinci yükleme farklı renk olsun. Aynı kırmızı görselin üzerine yazılması mevcut bayt eşitliğinden anlaşılmayabilir. |
| public_seo:12–son | Koru | Sitemap, lastmod, yayın sınırı, eski API biçimi, gruplama, şehir, filtre, ETag, 304 ve silme sonrası 404. Sarmalayıcı gerçek depolamayı çağırdığı için okuma sayısı önbellek davranışına dair kanıt. |
| frontend analytics ve client-seo | Koru | Rıza, iptal, yönetici rotası, özel veri temizliği, tekil sayfa görüntüleme ve istemci meta değişimi. DOM dublöründe querySelectorAll her düğümü döndürüyor. İlgisiz bir başlık öğesinin korunmasını gerçek seçici davranışıyla sınamak gerekir. |
| frontend seo:86,117,159,165 | Tekrarlanan kontrolleri ayıkla | Aynı detay için canonical ve script güvenliği iki kez kontrol ediliyor. Tek yanıtta sayı, değer, JSON-LD ve başlangıç verisi tutarlılığını doğrula. Boş arama canonical yokluğu ve ofsetli yönlendirme korunmalı. |
| frontend static:10–son, seo:69–son | Koru, kırılganlığı azalt | Statik kabuk ve isteğe bağlı SSR farklı dağıtım yolları. Sıkıştırılmış CSS’de tam metin, HTML nitelik sırası, boşluk ve sabit düğüm indeksleri kırılgan. CSS kuralı, DOM niteliği, erişilebilir rol ve URL anlamını sınamayı tercih et. |

**Kaldırma adayı** olarak yalnızca yukarıdaki gereksiz POST hazırlıkları ve tekrarlanan doğrulamalar belirlendi. Tam test silmek için yeterli kanıt yok. Büyük senaryolarda bağımsız hata nedenlerini ayırmak yararlı. Örneğin test_editor_workflow içinde multipart doğrulama, yayın ve dosya yaşam döngüsü ayrı adımlara ayrılabilir. Aynı kullanıcı yolculuğunun uçtan uca bir örneği korunmalı.

## Eksik senaryolar ve kabul ölçütleri

| Öncelik | Alan | Beklenen doğrulama |
|---|---|---|
| P1 | Eşzamanlı yazma | İki bağımsız bağlantıda aynı sürümle iki düzenleme. Bir başarılı kayıt, bir 409. Aynı kullanıcı ve mekana paralel ikinci yorumda tek değerlendirme. Şu an sıralı çakışma ve doğrudan constraint denemesi var. |
| P1 | Oturum ve yetki | Kontrollü monotonic saat ile oturum süresi, eski token’ın yeniden giriş sonrası iptali, giriş penceresi sonunda tekrar erişim. Yeni alt rotalarda anonim, yanlış rol ve eksik CSRF matrisi. Aktif admin dışındaki kişiye legacy atama reddi. |
| P1 | Medya ve veri bütünlüğü | Supabase 404, 5xx, ağ hatası ve silme sorunu. Geçerli anahtarla eksik dosya, 8 MiB ve piksel sınırı, animasyon, EXIF. Yüklemeden sonra DB hatasında yeni dosya temizliği. 1200 px ve genişlikler arası ETag, yayından kaldırma sonrası eski doğrulayıcıyla 404. |
| P1 | Frontend API uyumluluğu | Gerçek FastAPI yanıtlarıyla getPlaces, getVenuePage, adminRequest ve hata biçimi. 401 oturum olayı, 403, 409, 428, 429 Retry-After, 422, 503, iptal ve tekrar deneme. Multipart, X-Place-Version ve X-Admin-Request başlıklarını doğrula. |
| P1 | Statik dağıtım | Üretilmiş dist ve yerel gerçek API ile /api, /sitemap.xml ve /mekanlar/* yönlendirmeleri. Yayın, taslak, tekrar yayın ve silme sonrası liste, detay, yorum, küçük resim, sitemap ve lastmod birlikte değişmeli. Statik wildcard’ın geçersiz ID için 200 döndürebildiği önceki sürüm kaydında belgeli. |
| P2 | İstemci ve GA4 | Arama, filtre, sayfalama, geri navigasyon, karşılaştırma, galeri ve yönetim formu. Ön yükleme hatasında normal fetch, eski isteğin iptali, başlık temizliği. GA betik yükleme hatası, sekmeler arası rıza, depolama hatası ve kişisel veri sızıntısı. |
| P2 | Operasyon | admin_password ve attribute_legacy_evaluations CLI çıkışları, geçersiz girdi ve güvenli hata. Üretim benzeri başlangıçta migration başarısızlığı ve sağlık denetimi. |

## Önerilen çalışma düzeni

1. **Geliştirme.** Hızlı yerel koşuyu açıkça etiketle. Servisler olmadan 96 geçen vaka, değişiklikle ilgili PG/Redis testleriyle tamamlanmalı. İstemci SEO ve GA4 için ilgili Node dosyaları yeterli. Şema, sağlayıcı adaptörü ve statik dosya değişikliklerinde ilgili entegrasyonu çalıştır.
2. **PR.** Her değişiklikte tam backend ve frontend işleri paralel çalışsın. Mevcut [workflow](../../.github/workflows/backend-ci.yml) backend, PG, Redis, migration ve imaj derlemesini kapsıyor. Frontend için npm ci ve npm test ekle. CI’da servis kaynaklı beklenmeyen skip ve başarısızlıkları görünür kıl. JUnit ve kapsam çıktısı sakla. AI/RAG sözleşme ve gerçek altyapı testlerini ayrı raporla.
3. **CI ve gece koşusu.** Bağımlılık sürümlerini kaydet. Tekrarlı karışık sıra, izole şema, eşzamanlılık ve migration testleri çalıştır. Yeni kritik dallar için değişiklik bazında inceleme yap. Kapsam veya test sayısı için keyfi eşik koyma. Hata tekrarında ilk sonucu sakla.
4. **Sürüm.** Temiz kurulum ve eski veri yükseltmesi, dağıtım adayının statik dosyaları, gerçek API ve önbellek başlıkları, yetki, sitemap ve GA4 rıza davranışı kontrol edilmeli. Üretimde salt okunur sağlık, public API, sitemap ve statik içerik kontrolleri. Yazma ve moderasyon senaryoları izole ortamda. Gerçek model değerlendirmesi ayrıca yetkilendirilmeli.
5. **Onay sonrası sıralama.** Önce izolasyon, sonra eksik güvenlik ve veri bütünlüğü senaryoları, ardından fixture optimizasyonu ve tekrarların azaltılması. Her adımı ayrı diff ile incele. Test adlarının önce/sonra karşılığını, kaybolan dalları ve kritik davranışı bozduğunda yakalanan hatayı göster. Özellikle erişim engeli, yayın koşulu, eski sürüm kontrolü ve cache doğrulamasında hedefli mutasyonları yalnızca geçici kopyada dene.

## Yeniden üretim ve sınırlar

Git kökü ve üst dizinlerde uygulanabilir AGENTS.md bulunmadı. Superpowers worktree ve doğrulama adımları, Graphify yerel AST çıkarımı ve sorguları kullanıldı. Grafik 120 kod dosyası, 1.684 düğüm, 4.742 bağlantı içerdi. pyproject.toml ve sembol üretmeyen dosyalar doğrudan incelendi. Sayılar pytest koleksiyonu ve Node sonuçlarından, süreler pytest aşamalarından alındı. Grafik bağımlılık incelemesinde kullanıldı.

Windows üzerinde mevcut sanal ortamın Python yolu geçersizdi. Yerel mekan-degerlendirme-platformu-backend:latest imajı yalnızca Python bağımlılıkları için kullanıldı. QA checkout’unun backend dizini salt okunur bağlandı ve /audit çalışma dizini ile PYTHONPATH önceliği verildi. Python 3.13.18, pytest 9.2.0, coverage.py 7.18.1, pgvector/pgvector:0.8.7-pg17-bookworm, redis:7.4-alpine. Geçici PostgreSQL ve Redis aynı izole ağ alanında çalıştı. Dış ağ, üretim ayarı, gerçek AI çağrısı ve tarayıcı otomasyonu kullanılmadı. Frontend Node 26.14.0, Vite 8.4.0, package-lock.json.

Backend dizininde yalnızca boş test veritabanına ait POSTGRES_* değişkenleriyle aşağıdaki sıra kullanılabilir. Tam koşuda RUN_POSTGRES_TESTS=1 ve TEST_REDIS_URL=redis://127.0.0.1:6379/0. Varsayılan koşuda bu iki değişken kaldırılır.

~~~text
python -m alembic upgrade head
python -m pytest -vv --durations=30 -o cache_dir=/tmp/cache
python -m coverage run --branch --source=app -m pytest
python -m coverage report -m
python -m alembic check
~~~

Profil için pytest.main çağrısı cProfile ile sarıldı. pytest_collection_finish fixture listesini, pytest_runtest_logreport setup, call ve teardown sürelerini kaydetti. Karışık koşuda pytest_collection_modifyitems içinde random.Random(4242).shuffle(items) kullanıldı. İzolasyon deneyi için ayrı boş veritabanında migration sonrası aşağıdaki iki vaka çalıştırıldı.

~~~text
python -m pytest -q tests/test_rag_backfill.py::test_watch_indexes_admin_creates_edits_and_publishes_without_reembedding tests/test_rag_backfill.py::test_production_web_service_reconciles_admin_review_changes
SELECT name, count(*) FROM venues GROUP BY name;
SELECT count(*) FROM places;
~~~

Frontend dizininde npm ci --ignore-scripts, npm test ve ardından aşağıdaki komut kullanıldı.

~~~text
node --test --experimental-test-coverage --test-coverage-include="src/*.ts" --test-coverage-include="server.mjs" tests/*.test.mjs
~~~

Denetim uygulama, test, üretim ayarı ve AI worktree’lerinde değişiklik yapmadan tamamlandı. Bulgular ve plan onay için sunuluyor.
