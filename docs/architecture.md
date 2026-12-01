# Mimari

## Uygulama planı

1. Git deposunu ve monorepo dizinlerini oluştur.
2. Veri modelini ve API sınırını belgeleyip ilk Alembic migration’ını hazırla.
3. FastAPI ve Vite iskeletlerini geliştir ve Compose ile başlatılabilir hale getir.
4. Sağlık testini, frontend derlemesini ve şema doğrulamasını çalıştır. Backend kontrollerini GitHub Actions’a ekle.

## Teknoloji kararları

| Teknoloji | Neden |
| --- | --- |
| Python ve FastAPI | Tür ipuçlarından doğrulama ve OpenAPI üretir. Python ileride veri işleme kodunun aynı dilde kalmasını sağlar. |
| PostgreSQL | Mekan, ziyaret ve değerlendirme ilişkilerini yabancı anahtarlar ve kısıtlarla korur. |
| SQLAlchemy 2 ve psycopg | SQLAlchemy ilişkisel şemayı Python’da tanımlar. Psycopg PostgreSQL bağlantısını sağlar. Senkron bağlantı ve işlem sınırları bu aşamada yeterli. |
| Alembic | Şema değişikliklerini Git’te izlenen, sırayla uygulanabilen migration’lar halinde tutar. |
| pgvector | Değerlendirme parçalarının vektörlerini PostgreSQL’de saklar ve cosine distance ile sıralar. |
| React, TypeScript ve Vite | React ekran bileşenlerini oluşturur, TypeScript API yanıtlarının tiplerini kontrol eder, Vite geliştirme sunucusunu ve derlemeyi sağlar. |
| Docker ve Compose | Backend, frontend ve PostgreSQL sürümlerini ekip için tutarlı hale getirir. Compose veritabanı hazır olduğunda migration’ı çalıştırır ve ardından API’yi başlatır. |
| pytest ve GitHub Actions | pytest HTTP sözleşmesini test eder. Actions aynı testi ve şema uyumunu push ve pull request’lerde kontrol eder. |
| Git ve GitHub | Git küçük değişikliklerin geçmişini tutar. GitHub pull request incelemesi ve CI sonuçları için ortak alan sağlar. |

[FastAPI test kılavuzu](https://fastapi.tiangolo.com/tutorial/testing/) · [SQLAlchemy bağlantı ayarları](https://docs.sqlalchemy.org/en/20/core/engines.html) · [pgvector](https://github.com/pgvector/pgvector) · [Compose başlangıç sırası](https://docs.docker.com/compose/how-tos/startup-order/)

## Çalışan bileşenler

```mermaid
flowchart LR
    Browser["Tarayıcı"] --> Frontend["React / Vite"]
    Browser --> Backend["FastAPI mekan API’si ve OpenAPI"]
    Compose["Docker Compose"] --> Migration["Alembic migration’ları"]
    Migration --> DB["PostgreSQL + pgvector"]
    Migration -->|Başarılı| Backend
    Backend --> DB
    Backend --> Photos["Yerel fotoğraf deposu"]
```

React, public mekan sayfalarını ve oturum korumalı admin ekranlarını sunar. Yerelde Vite, aynı origin üzerinden gelen `/api/v1` isteklerini FastAPI’ye iletir. Mekan kayıtları PostgreSQL’de, yüklenen görseller fotoğraf deposunda tutulur. Admin oturum durumu backend sürecinin belleğindedir. `GET /health` API sürecinin ayakta olduğunu bildirir.

## Agent çalışma alanları

| Alan | Sahiplik | Ortak bağımlılık |
| --- | --- | --- |
| Backend / Database | `backend/app/`, `backend/alembic/` ve içerik API’leri | Veri kuralları, API şemaları ve migration sırası |
| Frontend / Admin UI | `frontend/`, ziyaretçi ve yönetim arayüzleri | Yanıt tipleri ve hata biçimi üzerinde mutabakat sağlandıktan sonra örnek JSON ile ilerleyebilir. Yazma işlemleri admin erişimine bağlıdır. |
| AI / RAG | `backend/app/rag/` içinde embedding arayüzü ve kaynak bağlantılı semantik arama | `ReviewChunk` metin parçalarını saklar. İndeksleme ve cevap üretimi sonraki aşamada bağlanır. |
| Testing / Code Review | `backend/tests/`, CI ve pull request incelemesi | Sağlık ve migration kontrollerini sürdürür. Veri bütünlüğü ve API örneklerinden ek testler çıkarır. |

[Veri modeli](data-model.md) ve [API sözleşmesi](api-contract.md) paralel çalışma öncesi ortak referanstır.

## Git çalışma düzeni

- `main` dalı ortak temel. Ayrı dallar ve küçük pull request’ler değişiklikleri izlemeyi kolaylaştırır. Örnek dal adları `feat/place-api`, `feat/admin-ui` ve `test/data-integrity`.
- Aynı tabloyu, migration zincirini veya API biçimini etkileyen değişikliklerde önce ilgili sözleşmeyi güncelle ve üzerinde anlaş. Şema değişikliği migration ile, HTTP değişikliği sözleşme ve ilgili test ile aynı pull request’te ilerler.
- Birleştirmeden önce CI sonucu ve migration head’i kontrol edilir. Uygulanmış bir migration’ı yeniden yazmak yerine sonraki değişiklik için yeni revizyon eklenir.

## RAG veri akışı

```mermaid
flowchart LR
    Structured["İlçe ve kategori"] --> SQL["SQL filtreleri ve yayın koşulları"]
    Query["Serbest metin"] --> Embed["EmbeddingProvider"]
    Embed --> Search["pgvector cosine distance"]
    SQL --> Search
    Chunks["ReviewChunk ve canlı kaynak metni"] --> Search
    Search --> Hits["Alıntı, mesafe ve mekan bağlantısı"]
```

- Yalnızca yapılandırılmış aramada mevcut mekan listesi SQL filtrelerini kullanır. Semantik aramada `semantic_search` serbest metni enjekte edilen `EmbeddingProvider` ile vektöre çevirir. İlçe ve kategori ayrıca verilirse aynı SQL filtreleri arama adaylarına uygulanır.
- Repository, model kimliği ve boyutu uyumlu parçaları public yayın koşullarına göre süzer. Parçanın parmak izi, bağlı olduğu canlı `places.short_review` veya tarihsel `reviews.body` metninin tamamından hesaplanan SHA-256 ile eşleşmelidir. Parçanın içeriği aynı kaynak metinde birebir bulunmalıdır. Sorgu vektörü uygulamada, saklı vektör pgvector ile normalize edilir. PostgreSQL uygun parçaları cosine distance ile küçükten büyüğe sıralar. Eşit mesafelerde parça kimliği sıralamayı belirler. Çağıran kod azami mesafe verebilir ve uygun kanıt yoksa boş liste alır.
- Sonuç parça kimliği, kaynak alanı, varsa tarihsel yorum kimliği, mekan adı ve kimliği, alıntı, mesafe ve `/mekanlar/{place_id}` bağlantısını sağlar. Bir mekanın birden fazla alıntısı dönebilir.
- `EmbeddingProvider` sorgu ve belge vektörlerini ayrı yöntemlerle üretir. İmplementasyon model kimliğini ağırlık, revizyon ve embedding ayarlarıyla birlikte sürümlemeli ve çıktı boyutunu bildirmelidir. Deterministik sağlayıcı yalnızca entegrasyon testlerinde kullanılır. Üretim sağlayıcısı ve indeksleme işi sonraki aşamada bağlanır.
- İndeksleme kodu `store_chunk_embedding` yöntemine parçalama sırasında okunan tam kaynak metni ve üretilen vektörü birlikte verir. Yöntem, normalize edilmiş vektörü, model kimliğini ve kaynak parmak izini aynı satıra yazar. Sorgu ve yazma sınırları sıfır vektörleri ve sonlu olmayan bileşenleri reddeder. Sağlayıcının boyutu sorgu vektörü üretilmeden önce doğrulanır.

### Sonraki aşama

Türkçe değerlendirmeler ve temsili sorgularla açık kaynaklı yerel embedding modellerini isabet ve donanım maliyeti açısından karşılaştır. Seçilen modelle kaynak metinleri parçalara ayırıp ilk indekslemeyi ve güncellemeleri çalıştır. Model seçildikten sonra tam taramanın gecikmesini ölçerek üretim vektör indeksi stratejisini belirle. Yerel LLM’e doğrulanmış alıntıları ve mekan bağlantılarını ilet. Cevapta ilgili mekan kaynaklarını göster ve yeterli kanıt yoksa bunu açıkça belirt.
