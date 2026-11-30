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
| pgvector | İleride değerlendirme parçalarının vektörlerini mevcut veritabanında saklamaya izin verir. Model, boyut ve arama indeksi RAG aşamasında seçilecek. |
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
| AI / RAG | Gelecekte parçalara ayırma, embedding, arama ve kaynak bağlantıları | `ReviewChunk` ve `EmbeddingJob` şemalarını kullanır. Önce gerçek değerlendirme örnekleri ve model seçimi gerekir. |
| Testing / Code Review | `backend/tests/`, CI ve pull request incelemesi | Sağlık ve migration kontrollerini sürdürür. Veri bütünlüğü ve API örneklerinden ek testler çıkarır. |

[Veri modeli](data-model.md) ve [API sözleşmesi](api-contract.md) paralel çalışma öncesi ortak referanstır.

## Git çalışma düzeni

- `main` dalı ortak temel. Ayrı dallar ve küçük pull request’ler değişiklikleri izlemeyi kolaylaştırır. Örnek dal adları `feat/place-api`, `feat/admin-ui` ve `test/data-integrity`.
- Aynı tabloyu, migration zincirini veya API biçimini etkileyen değişikliklerde önce ilgili sözleşmeyi güncelle ve üzerinde anlaş. Şema değişikliği migration ile, HTTP değişikliği sözleşme ve ilgili test ile aynı pull request’te ilerler.
- Birleştirmeden önce CI sonucu ve migration head’i kontrol edilir. Uygulanmış bir migration’ı yeniden yazmak yerine sonraki değişiklik için yeni revizyon eklenir.

## Model seçimi

Türkçe değerlendirme örnekleri hazır olduğunda embedding ve LLM seçeneklerini Türkçe sorgularda isabet, kaynak doğruluğu, maliyet ve kurulum kolaylığına göre karşılaştır. Vektör boyutu ve uygun indeks bu karara bağlıdır.
