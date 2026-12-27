# Tadimetre · QA iyileştirmeleri

**27 Aralık 2026 · qa/test-suite-audit · temel revizyon b5fbe88**

Bu belge 691 vakalık ilk uygulama aşamasını kaydeder. [Son CI ve izolasyon doğrulaması](ci-dogrulama.md) 693 vakayı kapsar.

**691/691 vaka geçti.** 659 backend vakası, 30 standart frontend vakası ve 2 ayrı HTTP sözleşme vakası. Önceki 664 vakaya 27 yeni vaka eklendi. Uygulama ve üretim ayarları için değişiklik gerektiren bir hata saptanmadı. [İlk denetim](rapor.md) · [Güncel ölçüm dökümü](olcumler-sonrasi.md) · [Vaka listesi](vakalar-sonrasi.csv) · [AI/RAG](ai-rag.md) · [CV ve ATS](envanter.md)

## Önce ve sonra

| Ölçüm | b5fbe88 | İyileştirme sonrası |
|---|---:|---:|
| Backend, tam koşu | 642 · 51,82 sn | 659 · 45,21 sn |
| Backend, aynı ortamda tekrar | — | 659 · 45,32 sn |
| Karışık sıra, tohum 4242 | 642 · 56,58 sn | 659 · 42,45 sn |
| Varsayılan pytest | 96 geçti, 546 atlandı · 4,58 sn | 108 geçti, 551 atlandı · 4,50 sn |
| Backend, cProfile ve coverage.py | 642 · 67,52 sn | 659 · 56,31 sn |
| Frontend, npm test ve derleme | 22 · 5,29 sn | 30 · 5,40 sn |
| Frontend, Node test süresi | 362,92 ms | 436,17 ms |
| Ayrı FastAPI sözleşme koşusu | — | 2 · 1,38 sn |
| Python satır | 3.819/4.083 · %93,53 | 3.839/4.083 · %94,02 |
| Python dal | 1.176/1.372 · %85,71 | 1.186/1.372 · %86,44 |
| scrypt öz süresi ve çağrı sayısı | 22,03 sn · 148 | 10,48 sn · 70 |
| hash_password | 71 çağrı | 7 çağrı |

Tam koşu ilk ölçümde %12,8, tekrarda %12,5 daha kısa sürdü. Karışık sıra farkı %25,0. Bunlar tek ortamda gözlenen sürelerdir. Vaka sayısı, başlatma maliyeti ve çalışma sırası değiştiği için hız farkının tamamı tek bir değişikliğe bağlanamaz. Ek 12 yerel medya vakası varsayılan pytest koşusunda geçti. Yeni 5 PostgreSQL vakası bu koşuda atlandı.

Backend duvar süreleri Docker ve günlük yazımı dahil 48,97, 48,76, karışık sırada 45,57 ve profilde 62,73 sn. Varsayılan koşu 7,28 sn. Aynı Python 3.13.18, pytest 9.2.0, coverage.py 7.18.1, PostgreSQL 17 ve pgvector, Redis 7.4 imajları kullanıldı. Backend kaynakları salt okunur bağlandı. Frontend standart koşu Node 26.14.0 ve Vite 8.4.0 ile çalıştı. Sözleşme testleri yerel Docker frontend imajında Node 24.24.0 ile çalıştı. Sözleşme süresi sunucu hazırlığı ve migration hariçtir.

### Doğrulanan değişiklikler

- **Hazırlık.** 15 iş akışı testindeki üçlü hesap kurulumu yerine ihtiyaca göre giriş yapan fixture kullanıldı. Yalnızca kimlik bilgisi gereken kayıtlar için giriş yapılmadı. İki test parolasının özetleri süreç içinde birer kez hesaplandı. Oturum ve kullanıcı kayıtları test başına oluşturuldu. Gerçek scrypt doğrulaması, yanlış parola, hesap oluşturma, pasif hesap ve rol kontrolleri korundu. Profilde toplam hazırlık süresi 17,684 sn’den 2,182 sn’ye düştü. İşlemlerin bir kısmı test çağrısına taşındığı için toplam süre ve scrypt öz süresi de karşılaştırıldı.
- **Eşzamanlılık.** [İki yeni test](../../backend/tests/test_concurrent_edits.py) PostgreSQL satır kilidi öncesinde iki ayrı bağlantıyı senkronize ediyor. Aynı sürümle yapılan düzenlemeler 200 ve 409 döndü. Yalnızca kazananın metni ve sürümü kalıcı oldu. Aynı kullanıcının ikinci değerlendirmesinde 201 ve 409 alındı. Tek taslak kaldı ve kamuya açılmadı. Fixture, kendi benzersiz kullanıcı ve mekan verilerini finally içinde temizliyor.
- **Güvenlik.** Monotonic saatle oturum sonu, eski çerezin yeniden girişle iptali ve giriş kotasının pencere sonundaki davranışı sınandı. Oturum sözlükleri ve giriş denemeleri fixture kapsamına alındı. Güvenlik testinde doğrudan küresel koleksiyon temizliği yerine geçici koleksiyonlar kullanıldı.
- **Medya.** Supabase 404, 409, 500 ve zaman aşımı, idempotent silme, yerel dosya yokluğu, boyut ve piksel sınırları, animasyon, EXIF ve yön düzeltme eklendi. Depolama dublörüyle gönderilen gerçek WebP açılarak doğrulandı. Aynı anahtara farklı renkli yükleme denendi. SQLAlchemy üzerinden fotoğraf INSERT hatası tetiklendi. Kayıt ve dosya kalmadığı kontrol edildi. Thumbnail önbelleği test başına temizlendi. Taslağa dönüşte eski ETag ile 404 doğrulandı.
- **Tekrarlar.** Geçerli puanların bütün POST ve PATCH varyantları korundu. Tek kayıt kullanılarak her güncellemede değer değiştirildi. Ham JSON POST vakalarındaki gereksiz ilk kayıt kaldırıldı. Silme öncesi fotoğraf varlığı ve geçersiz güncelleme sonrası kalıcı puan kontrol edildi. Sağlık testi ortak HTTP fixture’ını kullanıyor. SSR canonical sayımı tek yanıtta yapılıyor.
- **İstemci.** Türkçe filtreler, hatalı sayfalama, ön yükleme başarısızlığı, iptal, 429 Retry-After, JSON olmayan 503, oturum olayı, SEO güvenliği, GA4 betik hatası ve sekmeler arası rıza kontrolleri eklendi. [HTTP sözleşmesi](../../frontend/tests/fastapi.contract.mjs) gerçek FastAPI üzerinde multipart, oturum, editör onayı, 403, 404, 409, 422, katalog ve detay yanıtlarını doğruluyor. Node’da çerez aktarımı açıkça yapılıyor. Tarayıcı davranışı için ayrı doğrulama gerekir.

### Kapsam

| Kaynak | Önce satır / dal | Sonra satır / dal |
|---|---|---|
| app/assistant ve app/rag | %92,92 / %84,95 | %92,92 / %84,95 |
| Diğer app/ modülleri | %94,75 / %88,20 | %96,21 / %91,30 |
| photo_storage.py | 125/151 · 25/36 | 144/151 · 34/36 |
| auth.py | 171/176 · 39/44 | 172/176 · 40/44 |

237 Python işlevi 659 vaka üretiyor. 548 PostgreSQL, 3 Redis, 35 bağımsız ASGI ve 73 yerel vaka var. Kapsam paydaları sabit. Aynı kaynakta 20 ek satır ve 10 ek dal çalıştı.

| Node V8 | Dosya | Satır | Dal | İşlev |
|---|---:|---:|---:|---:|
| Önce, server.mjs, api.ts, analytics.ts | 3 | %85,12 | %82,28 | %65,96 |
| Sonra, aynı üç dosya | 3 | %94,16 | %85,25 | %82,69 |
| Sonra, genişletilmiş npm run test:coverage | 9 | %72,38 | %85,71 | %60,78 |
| Ayrı HTTP sözleşmesi, Node 24 | 2 | %87,19 | %76,81 | %68,57 |

İlk ölçümde SEO kodu veri URL’sinden yükleniyordu. Test yükleyicisi kaynak URL’lerini koruyor, TSX ve TypeScript parametre özelliklerini mevcut TypeScript paketiyle dönüştürüyor. V8 artık seo.ts, routes.ts, admin-api.ts, components.tsx, navigation.tsx ve photo-layout.ts dosyalarını da raporluyor. SEO satır kapsamı %96,53. Yüklenmeyen modüller V8 raporuna girmez. Genişletilmiş dokuz dosyanın oranı ile ilk üç dosya doğrudan karşılaştırılamaz. TSX kaynak eşlemesi ve tarayıcıya bağlı bileşenler için ilave doğrulama gerekir. Sözleşme ölçümü ayrı tutuldu.

## İzolasyon ve kalan riskler

| Kontrol | venues | Diğer sekiz iş tablosu |
|---|---:|---:|
| Başlangıç, hedefli testler ve ilk sözleşme sunucusu kapandıktan sonra | 0 | 0 |
| Birinci tam koşu | 3 | 0 |
| İkinci tam koşu | 6 | 0 |
| Karışık sıra | 9 | 0 |
| Kapsam ve profil | 12 | 0 |
| 158 uygulama vakası ve iki tekrarlı sözleşme koşusu sonrası | 12 | 0 |

Dört tam koşu sonrasında İndekslenebilir mekan, Güncel isim ve Otomatik indeks adları dörder kez bulundu. Bu, ilk denetimde iki RAG testine kadar izlenen üç kayıtla eşleşiyor. Redis DBSIZE 0. Alembic check yeni işlem bulmadı. İzole test veritabanı ve Redis konteynerleri durduruldu. Beş AI/RAG dosyasındaki 501 vaka korundu. [İzolasyon açığının ilk deneyi](rapor.md)

Kalan riskler arasında gerçek tarayıcı çerez davranışı, React etkileşimleri, statik dağıtım yönlendirmeleri, Supabase’in gerçek hizmet hataları ve yeni AI mimarisindeki indeksleyici temizliği var. Eşzamanlı testler tek süreçte ayrı bağlantılar kullanıyor. Tam paketin paralel işçi güvenliği ölçülmedi. Kapsam testlerinin dış servis ve model doğruluğu iddiaları sınırlıdır.

## Tekrar çalıştırma

Tam backend için [ilk rapordaki](rapor.md) aynı boş veritabanı ve Redis ayarlarını kullan. Karışık sıra için 4242, profil için aynı cProfile ve coverage.py ayarları kullanıldı. Beş asistan dosyasını hariç tutan kontrol için pytest’e ilgili dosyalar için --ignore seçenekleri verildi. Frontend standart koşu ve kapsam ölçümü ayrı komutlar.

~~~text
npm test
npm run test:coverage
node --test --experimental-test-coverage --test-coverage-include="src/api.ts" --test-coverage-include="src/analytics.ts" --test-coverage-include="server.mjs" tests/*.test.mjs
~~~

Sözleşme koşusu için yalnızca boş, migration uygulanmış, geçici PostgreSQL kullan. Backend dizininde PYTHONPATH=., RUN_POSTGRES_TESTS=1, POSTGRES_HOST=127.0.0.1 ve test veritabanı bilgileriyle aşağıdaki komutu çalıştır. Sunucu yalnızca loopback üzerinde dinler ve tüm yazmaları dış transaction içinde tutar. İstemci tamamlandıktan sonra sunucuyu durdur.

~~~text
python tests/contract_server.py
~~~

Frontend dizininde TADIMETRE_TEST_API=http://127.0.0.1:8765 ile çalıştır.

~~~text
npm run test:contract
~~~

Yerel Git hariç tutma listesine /.worktrees/ eklendi. QA dalında aynı kural .gitignore dosyasına da eklendi. Değişiklikler onay için çalışma dizininde bırakıldı.
