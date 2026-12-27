# Tadimetre · CI ve test izolasyonu

**27 Aralık 2026 · qa/test-suite-audit · temel revizyon b5fbe88**

**693/693 vaka geçti.** 661 backend, 30 frontend ve 2 gerçek FastAPI sözleşme vakası. Bu aşamada tek Supabase yapılandırma vakası üç bağımsız negatif vakaya ayrıldı. Beş AI/RAG dosyasındaki 501 vaka korundu.

[İlk denetim](rapor.md) · [Önceki iyileştirmeler](uygulama.md) · [693 vaka](vakalar-ci.csv) · [Süre ve kapsam dökümü](olcumler-ci.md) · [RAG izolasyonu](rag-izolasyonu.md) · [CV ve ATS](envanter.md)

## Ölçümler

| Ölçüm | b5fbe88 | Önceki QA | Son QA |
|---|---:|---:|---:|
| Backend, tam koşu | 642 · 51,82 sn | 659 · 45,21 sn | 661 · 40,35 sn |
| Backend, tekrar | — | 659 · 45,32 sn | 661 · 42,85 sn |
| Karışık sıra, tohum 4242 | 642 · 56,58 sn | 659 · 42,45 sn | 661 · 42,10 sn |
| Varsayılan pytest | 96 geçti, 546 atlandı · 4,58 sn | 108 geçti, 551 atlandı · 4,50 sn | 110 geçti, 551 atlandı · 3,99 sn |
| Profil ve kapsam | 642 · 67,52 sn | 659 · 56,31 sn | 661 · 57,87 sn |
| Frontend npm test, derleme dahil | 22 · 5,29 sn | 30 · 5,40 sn | 30 · 5,16 sn |
| Node test koşucusu | 362,92 ms | 436,17 ms | 440,02 ms |
| FastAPI sözleşme testleri | — | 2 · 1,38 sn | 2 · 1,42 sn |
| Python satır | 3.819/4.083 · %93,53 | 3.839/4.083 · %94,02 | 3.839/4.083 · %94,02 |
| Python dal | 1.176/1.372 · %85,71 | 1.186/1.372 · %86,44 | 1.186/1.372 · %86,44 |
| scrypt çağrıları ve öz süre | 148 · 22,03 sn | 70 · 10,48 sn | 70 · 10,40 sn |
| hash_password çağrıları | 71 | 7 | 7 |

Son koşularda 237 Python işlevi 661 vaka üretti. 548 PostgreSQL, 3 Redis, 35 bağımsız ASGI ve 75 yerel vaka vardı. Tam koşuda atlama yoktu. Varsayılan koşuda PostgreSQL ve Redis etkinleştirilmedi. Profilde pytest hazırlığı 2,317 sn, test çağrıları 50,920 sn ve temizlik 0,500 sn tuttu. Profil araçlarının ek yükü ve süreç başlatma süreleri ayrı tutuldu.

Backend duvar süreleri sırasıyla 43,56, 46,22, 45,20 ve profilde 63,70 sn. Varsayılan koşu 6,21 sn. Sözleşme koşusu sunucunun başlaması, sağlık denetimi ve kapanışı dahil 4,48 sn sürdü. Tablodaki 1,42 sn Node test süresidir. Bu ölçümler yerel tekil koşulardır. Son aşama için kalıcı hız kazanımı veya token tasarrufu hesaplanmadı.

### Kapsam ve ölçüm yöntemi

Python 3.13.18, pytest 9.2.0, coverage.py 7.18.1 ve cProfile ile önceki koşullara benzer ortam kullanıldı. PostgreSQL 17 ve pgvector, Redis 7.4, Docker ağ izolasyonu ve salt okunur backend kaynakları korundu. Karıştırma için random.Random(4242).shuffle(items) uygulandı. Profilde pytest.main, cProfile ile sarıldı. Fixture bağımlılıkları ve test aşamaları pytest hook’larıyla kaydedildi. Kapsam yalnızca app/ kaynaklarını içeriyor.

- Asistan ve RAG modülleri 2.519/2.711 satır ve 892/1.050 dal. Diğer modüller 1.320/1.372 satır ve 294/322 dal.
- photo_storage.py 144/151 satır, 34/36 dal. Yeni vakalar aynı yapılandırma kontrolünün farklı koşullarını ayrı ayrı doğruluyor. Önceki QA ölçümüne göre kapsanan satır ve dal sayısı sabit.
- Node 26.14.0 ve Vite 8.4.0 ile karşılaştırılabilir frontend koşusu yapıldı. V8 sonuçları önceki QA ile aynı. Üç dosyada satır %94,16, dal %85,25, işlev %82,69. Genişletilmiş dokuz dosyada sırasıyla %72,38, %85,71 ve %60,78. Yüklenmeyen modüller kapsam dışında.
- Node 24.24.0 ile Linux ortamında ayrıca npm ci --offline ve npm test çalıştı. Kilit dosyası temiz kurulumda doğrulandı. TypeScript, iki Vite derlemesi, statik üretim ve 30 test geçti. Yerel önbellek kullanıldı. CI komutu npm ci.

## Değişiklikler ve hedefli kanıt

1. [Bellek içi kota testleri](../../backend/tests/test_security.py) · İzole ağda devralınan REDIS_URL, erişilemeyen yerel 127.0.0.1:1 adresine ayarlandı. Önce üç testin tamamı beklenen 422 yerine 503 aldı. Fixture, REDIS_URL değerini test süresince kaldırıp sayaçları ayırdı. Aynı koşulda dört güvenlik ve üç gerçek Redis testi geçti. Redis DBSIZE 0.
2. [Supabase yapılandırması](../../backend/tests/test_photo_storage.py#L66) · Geçerli ayarlar üzerinden HTTP URL, eksik anahtar ve hatalı bucket ayrı sınandı. Alternatif servis anahtarının ortamdan gelmesi engellendi. Üç vaka da tam RuntimeError mesajını doğruladı.
3. [Çoklu değerlendirme](../../backend/tests/test_multi_review.py#L104) ve [thumbnail önbelleği](../../backend/tests/test_public_seo.py#L121) · İki fazla HTTP isteği kaldırıldı. Tek kart ve temsilci kimliği aynı yanıttan kontrol edildi. İkinci 800 px isteği hem önbellek isabeti hem ETag farkı için kullanıldı. İlk okuma, 304, taslak ve silme sonrası 404 korundu. Medya ve iki ilgili akışta 19 vaka geçti.
4. [AGENTS.md](../../AGENTS.md) · Hedefli gezinme, risk bazlı test seçimi, PR doğrulaması, yalıtım ve AI değerlendirmesi için kısa İngilizce rehber. Gerekli araştırma kapsamı riske göre genişletilebilir.

## CI kalite kapıları

[GitHub Actions](../../.github/workflows/backend-ci.yml) push ve pull request olaylarında üç bağımsız iş tanımlar. Mevcut backend işinin adımları korunmuştur.

| İş | Doğrulama | Yerel kanıt |
|---|---|---|
| backend | Python 3.13, PostgreSQL/pgvector, Redis, Alembic upgrade, pytest, alembic check, downgrade base, upgrade head, production hedefli Docker derlemesi | Tam regresyon, migration çevrimi ve imaj derlemesi geçti. Yeniden oluşturulan dokuz iş tablosu boştu. |
| frontend | Node 24, npm ci, npm test | Temiz bağımlılık kurulumu, TypeScript, istemci ve SSR derlemesi, prerender ve 30 test geçti. |
| fastapi-contract | Ayrı PostgreSQL servisi ve contracts veritabanı, migration, Python ve Node, gerçek HTTP | İki vaka geçti. Test süreci kapandığında dokuz iş tablosu boştu. |

[Çalıştırıcı](../../backend/tests/run_contract.py) süreç çıkışını ve /health yanıtını kontrol eder. Hazır olma süresi 30 saniyeyle sınırlı. İstemci çıkış kodu iletilir. Sunucu finally içinde sonlandırılır. On saniyede kapanmazsa zorla durdurulur. CI adımı beş dakika ile sınırlıdır.

| Deney | Çıkış | Sonuç |
|---|---:|---|
| Normal koşu | 0 | Sağlık 200, iki test geçti, sunucu kapandı, port serbest. |
| Yanlış istemci hedefi | 1 | İki istemci testi beklenen şekilde başarısız oldu, sunucu kapandı, port serbest. |
| RUN_POSTGRES_TESTS=0 | 1 | Sunucu başlangıçta reddetti, istemci çalışmadı, port serbest. |

YAML yapısı PyYAML ile kontrol edildi. GitHub Actions üzerinde uzak koşu başlatılmadı. Başarı, test hatası ve erken çıkış doğrulandı. Zorla sonlandırma ve CI iptali ayrıca denenmedi. Test ortamı yerel kimlik bilgilerini kullanıyor. Hosted model çağrısı, ücretli servis ve üretim erişimi gerekmedi.

### Yeniden çalıştırma

Backend için [başlangıç komutları](rapor.md) ve [önceki test ortamı](uygulama.md) geçerli. Sözleşme adımı için boş, migration uygulanmış ayrı veritabanı kullan. Backend dizininde POSTGRES_HOST=127.0.0.1, POSTGRES_DB=contracts, test bağlantı bilgileri, PYTHONPATH=., RUN_POSTGRES_TESTS=1 ve TADIMETRE_TEST_API=http://127.0.0.1:8765 tanımla. Frontend bağımlılıklarını npm ci ile kurduktan sonra backend dizininden çalıştır.

~~~text
python -m alembic upgrade head
python tests/run_contract.py
~~~

## Kalan riskler ve bakım etkisi

Hedefli koşuların ardından tüm iş tabloları boştu. Dört tam koşu sonrasında venues sayısı 3, 6, 9 ve 12 oldu. Diğer sekiz tablo boş kaldı. Üç mekan adının her biri dört kez görüldü. [Ayrı RAG izolasyon kaydı](rag-izolasyonu.md) yeni mimari için yeniden üretme ve kabul ölçütlerini içeriyor.

Ölçülen sonuçlar iki fazla isteğin kaldırılması, iki ek bağımsız yapılandırma vakası ve ortama bağlı üç başarısızlığın giderilmesidir. Beklenen bakım faydaları daha dar hata teşhisi, bağımsız CI sonuçları ve daha kısa kaynak gezinmesi. Bunların geliştirici süresine, CI toplam süresine ve ajan token tüketimine etkisi ölçülmedi. Tarayıcı etkileşimleri, gerçek Supabase ve hosted model kalitesi bu doğrulamanın dışında.
