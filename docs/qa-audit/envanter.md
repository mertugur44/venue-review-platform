# Tadimetre · Proje raporu, CV ve ATS envanteri

## Proje raporu için yöntem ve bulgular

Tadimetre’nin b5fbe88 revizyonunda 18 backend ve 4 frontend test dosyası incelendi. Pytest koleksiyonundaki 642 vaka, gerçek PostgreSQL 17, pgvector ve Redis 7.4 ile izole bir Docker ortamında çalıştırıldı. Node test koşucusuyla TypeScript kontrolü, Vite derlemesi ve statik sayfa üretimi sonrasında 22 frontend vakası doğrulandı. Tüm vakalar geçti. Sabit tohumla karıştırılmış backend koşusu da başarılıydı. Varsayılan pytest koşusunda servis bağımlılıkları nedeniyle 546 vaka atlandı.

Testler HTTP sözleşmesi, rol tabanlı erişim, oturum iptali, CSRF, yayın iş akışı, veritabanı kısıtları, migration geri dönüşü, medya depolama, SEO, önbellekleme, GA4 rızası ve asistanın kaynak doğrulaması açısından incelendi. Python satır kapsamı %93,53, dal kapsamı %85,71 ölçüldü. Frontend V8 ölçümü üç kaynak dosyasıyla sınırlıydı. Sahte sağlayıcılar kullanılarak test edilen yapay zekâ davranışları için gerçek model doğruluğu ölçülmedi.

cProfile ve pytest aşama süreleriyle parola türetme ve hesap hazırlığı maliyeti belirlendi. Üç tam koşudan sonra kalan dokuz mekan kaydının kaynağı, iki indeksleme testi yeni bir veritabanında ayrı çalıştırılarak doğrulandı. Her koşu üç kayıt bırakıyordu. İzolasyon, test verisi hazırlığı, eksik güvenlik ve davranış kontrolleri için önceliklendirilmiş plan hazırlandı.

## CV için örnek maddeler

- FastAPI ve React tabanlı Tadimetre’de 664 otomatik test vakasını denetledim. PostgreSQL, pgvector ve Redis entegrasyonlarını Docker’da çalıştırdım ve Python dal kapsamını %85,71 olarak ölçtüm.
- Pytest, coverage.py ve cProfile ile test sürelerini analiz ettim. Tekrarlanan hesap hazırlığını darboğaz olarak belirledim ve iki indeksleme testindeki veritabanı izolasyonu açığını bağımsız deneyle yeniden ürettim.
- Yetkilendirme, yayın, çoklu değerlendirme, API uyumluluğu, SEO ve GA4 rıza akışları için regresyon risklerini önceliklendirdim. Deterministik RAG sözleşme testlerini gerçek model değerlendirme ölçütlerinden ayırdım.

## ATS terimleri ve kanıtları

| Alan | Terimler | Kanıt |
|---|---|---|
| Test mühendisliği | QA audit, regression testing, unit testing, integration testing, API contract testing, negative testing, boundary value analysis, parameterized testing | 227 Python test işlevi, 79 parametrik işlev, HTTP hata sözleşmeleri, puan ve tarih sınırları |
| Python ve HTTP | Python, pytest, FastAPI, HTTPX, ASGITransport, TestClient, fixtures, monkeypatch, test doubles, mocking | Gerçek API çağrıları, uygulama bağımlılığı değiştirme, kontrollü sağlayıcılar |
| Veri | PostgreSQL, pgvector, SQLAlchemy, Alembic, Redis, transactions, savepoints, rollback, migration testing, database isolation, concurrency testing | Gerçek şema, veri kaybı korumaları, ayrı bağlantı, eşzamanlı kota ve kalıntı analizi |
| Frontend | React, TypeScript, Vite, Node.js, node:test, SSR, prerendering, HTML, JSON-LD, GA4, consent management | Üretim çıktısı, HTTP entegrasyonu, istemci meta verileri ve rıza davranışı |
| Güvenlik ve performans | RBAC, CSRF, session revocation, rate limiting, cache validation, ETag, HTTP 304, profiling, branch coverage, coverage.py, cProfile, V8 | Yetki ve gizlilik kontrolleri, koşullu istek, çağrı ve aşama profili |
| Mühendislik | Git worktree, Docker, GitHub Actions, CI review, reproducibility, AST analysis, Graphify, seeded test order | Bağımsız çalışma alanı, bağımlılık grafiği, sabit tohum, mevcut iş akışı incelemesi |
| AI/RAG | Retrieval-augmented generation, semantic search, vector search, grounding, evidence validation, fallback testing, evaluation design | Deterministik vektörler, gerçek pgvector, kaynak doğrulama, geçmiş ve model değerlendirme planı |

## Uygulama sonrası · proje raporu ve CV

Test hesapları ihtiyaca göre oluşturuldu ve yalnızca test verisine ait parola özetleri süreç içinde tekrar kullanıldı. Gerçek giriş ve yetki kontrolleri korundu. Aynı ortamda 642 vakalık 51,82 saniyelik backend koşusu, 659 vakayla 45,21 ve 45,32 saniyede tamamlandı. Eşzamanlı düzenleme ve ikinci yorum senaryoları iki bağımsız PostgreSQL bağlantısıyla doğrulandı. Oturum süresi, çerez yenileme, medya hataları ve işlem geri alma için regresyon kontrolleri eklendi.

- Pytest fixture’larını iyileştirerek backend regresyon paketine 17 vaka ekledim ve iki tekrarlı koşuda yaklaşık %13 süre kazanımı ölçtüm.
- PostgreSQL satır kilitleri ve iyimser sürüm kontrolü için eşzamanlı istek testleri geliştirdim. Aynı sürüme yazan isteklerden yalnızca birinin kalıcı olduğunu doğruladım.
- Node.js istemcisiyle gerçek FastAPI ve PostgreSQL arasında HTTP sözleşme testleri kurdum. Multipart yükleme, rol ayrımı, yayın, katalog ve sürüm çatışması davranışlarını sınadım.
- V8 kapsam raporunda ölçülebilen dosya sayısını üçten dokuza çıkardım. SEO, istemci API’si, navigasyon ve GA4 davranışlarını kaynak modüller üzerinden değerlendirdim.

**Ek ATS terimleri** · fixture optimization, deterministic time control, session expiration, cookie rotation, concurrency regression testing, optimistic concurrency control, PostgreSQL row locking, transaction rollback, fault injection, media processing, HTTP contract testing, multipart uploads, source maps, V8 coverage, test isolation.

Ölçüm şartları ve kalan riskler [uygulama raporunda](uygulama.md). Yeni CI kurulumu, tarayıcı E2E, AI izolasyon düzeltmesi ve gerçek model doğruluğu bu çalışmanın çıktıları arasında yer almıyor.

## CI ve test izolasyonu · son aşama

Bu aşamada GitHub Actions iş akışına bağımsız frontend ve FastAPI sözleşme işleri eklendi. Önceki bölüm ilk uygulama aşamasını kaydediyor. [Son doğrulama raporu](ci-dogrulama.md) · [CI iş akışı](../../.github/workflows/backend-ci.yml) · [Vaka dökümü](vakalar-ci.csv)

### CV · Türkçe

- Tadimetre’de 693 otomatik test vakasını doğruladım. GitHub Actions üzerinde backend, frontend ve HTTP sözleşme testleri için paralel kalite kontrolleri tanımladım. Adımları yerel Docker ortamında doğruladım.
- FastAPI ve Node.js arasında gerçek HTTP sözleşme testleri kurdum. İzole PostgreSQL, kontrollü sunucu başlatma, sağlık kontrolü, hata kodu aktarımı ve işlem temizliğini sınadım.
- Redis ortam değişkeni sızıntısını yeniden ürettim ve bellek içi kota testlerini yalıttım. Supabase yapılandırma doğrulamasını bağımsız negatif vakalara ayırdım.

### CV · English

- Verified 693 automated test cases for a FastAPI and React application. Defined parallel GitHub Actions quality checks for backend, frontend and API contracts and validated the commands locally in Docker.
- Built HTTP contract tests with a disposable PostgreSQL database, readiness polling, failure propagation and server cleanup. Verified authorization, publication, multipart uploads and stale-write handling.
- Reproduced and isolated inherited Redis configuration in rate-limit tests. Separated Supabase configuration failures into independent parameterized cases and removed redundant HTTP requests.

### ATS · Türkçe ve İngilizce

| Türkçe | English | Teknoloji ve uygulama |
|---|---|---|
| Sürekli entegrasyon, paralel işler, kalite kapıları | Continuous integration, parallel jobs, CI quality gates | GitHub Actions, YAML, push ve pull request, bağımlılık önbelleği, npm ci, pip, Docker imaj derlemesi |
| İzole servisler, sağlık kontrolü, süreç yönetimi | Service isolation, readiness checks, process lifecycle management | Python 3.13, subprocess, HTTPX, Uvicorn, sınırlı bekleme, çıkış kodu, sonlandırma ve temizlik |
| Birim, entegrasyon, regresyon ve sözleşme testleri | Unit, integration, regression and API contract testing | pytest, node:test, ASGITransport, FastAPI TestClient, gerçek HTTP, Node.js 24 ve 26, test dublörleri |
| Negatif test, sınır değer, parametreleştirme | Negative testing, boundary value analysis, parameterized testing | pytest fixtures, monkeypatch, Supabase Storage, HTTPS, anahtar ve bucket kontrolleri, hata enjeksiyonu |
| İşlem yalıtımı, geri alma, şema geçişleri | Transaction isolation, rollback, schema migrations | PostgreSQL 17, pgvector, SQLAlchemy, psycopg, savepoint, Alembic upgrade, downgrade ve check |
| Eşzamanlılık, iyimser sürüm kontrolü, satır kilitleme | Concurrency testing, optimistic concurrency control, row locking | Bağımsız bağlantılar, senkronizasyon bariyeri, HTTP 409/428, benzersizlik kısıtları |
| Yetkilendirme, oturum güvenliği, hız sınırlama | RBAC, session security, rate limiting | Bearer, CSRF, çerez yenileme, scrypt, Redis 7.4, kota pencereleri, güvenilir proxy |
| Medya işleme, önbellek doğrulama, görünürlük | Media processing, cache validation, publication visibility | Pillow, WebP, EXIF, multipart, ETag, HTTP 304, önbellek isabeti |
| Statik üretim, sunucu tarafı render, teknik SEO | Prerendering, server-side rendering, technical SEO | React 19, TypeScript, Vite 8, HTML, JSON-LD, sitemap, canonical, noindex, GA4 consent management |
| Kapsam, profil çıkarma, tekrarlanabilir deney | Line and branch coverage, profiling, reproducibility | coverage.py, cProfile, V8, source maps, sabit tohumla karışık test sırası, aşama süreleri |
| Kod gezinme, bağımlılık analizi, test bakımı | Code navigation, dependency analysis, test maintainability | Git worktree, ripgrep, AST, Graphify, AGENTS.md, hedefli regresyon, yeniden kullanılabilir fixture |
| Kanıta dayalı yanıt, anlamsal arama, değerlendirme tasarımı | Grounding, semantic search, retrieval-augmented generation, evaluation design | Deterministik vektörler, pgvector, kaynak parmak izi, sağlayıcı dublörleri, güvenli geri dönüş |

CV’de yerel olarak doğrulanan CI adımları ve test sonuçları kullanılabilir. Hosted model doğruluğu, üretim performansı, tarayıcı uçtan uca testleri ve ajan token tasarrufu bu ölçümlerin kapsamı dışında.
