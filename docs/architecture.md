# Mimari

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

[Veri modeli](data-model.md) veritabanı ilişkilerini, [API sözleşmesi](api-contract.md) HTTP yanıtlarını ve erişim kurallarını açıklar.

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
- `EmbeddingProvider` sorgu ve belge vektörlerini ayrı yöntemlerle üretir. İmplementasyon model kimliğini ağırlık, revizyon ve embedding ayarlarıyla birlikte sürümlemeli ve çıktı boyutunu bildirmelidir. Deterministik sağlayıcı yalnızca entegrasyon testlerinde kullanılır. API ve indeksleme işi aynı Cloudflare Workers AI embedding ayarlarını kullanır.
- İndeksleme kodu `store_chunk_embedding` yöntemine parçalama sırasında okunan tam kaynak metni ve üretilen vektörü birlikte verir. Yöntem, normalize edilmiş vektörü, model kimliğini ve kaynak parmak izini aynı satıra yazar. Sorgu ve yazma sınırları sıfır vektörleri ve sonlu olmayan bileşenleri reddeder. Sağlayıcının boyutu sorgu vektörü üretilmeden önce doğrulanır.

Cevap üretimine yalnızca doğrulanmış alıntılar ve mekan bağlantıları iletilir. Cevap ilgili kaynakları gösterir ve yetersiz kanıtı açıkça belirtir. [RAG değerlendirmesi](rag-retrieval-evaluation.md) Türkçe sorgular için ölçüm yöntemini açıklar.
