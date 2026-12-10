# Veri modeli

Fiziksel mekan kimliği `venues`, kullanıcı değerlendirmeleri `places` ve değerlendirme galerileri `photos` tablolarında tutulur. Kimlikleri PostgreSQL üretir.

```mermaid
erDiagram
    VENUES o|--o{ PLACES : degerlendirme
    USERS o|--o{ PLACES : degerlendiren
    PLACES ||--o{ PHOTOS : galeri
```

| Tablo | Alanlar ve kurallar |
| --- | --- |
| `venues` | `id`, `name`, `city`, `district`, `address`, `category` ve zaman damgaları. |
| `places` | `id`, `venue_id`, `reviewer_id`, `name`, `city`, `district`, `address`, `category`, `overall_rating`, `short_review`, `pros`, `cons`, `last_visit_date`, `status`, `created_at`, `updated_at`. Puan `NUMERIC` türündedir. Veritabanı 1.0–5.0 aralığını, 0.5 adımını ve `draft` / `pending_review` / `published` durumlarını doğrular. Eski kayıtlarda puan `NULL` olabilir. Yorum, artılar ve eksiler isteğe bağlı metinlerdir. |
| `photos` | `id`, zorunlu ve indeksli `place_id`, `url`, `storage_key`, `position`, isteğe bağlı `caption` ve eski satırları koruyan `visit_id`. En az bir fotoğraf referansı gerekir. Yüklenen görseller için depolama anahtarı saklanır. Mekan silindiğinde galeri satırları zincirleme silinir. |

Mekan satırı güncel değerlendirmedir. Tekrar ziyaret, aynı satırın tarihini ve değişen alanlarını günceller. Zaman damgaları saat dilimli, ziyaret tarihi takvim günüdür. API bir mekan ve galeri değişikliğini tek işlemde yazar.

## Mekan ve değerlendirme ayrımı

`0012_venue_evaluations` her mevcut `places` satırı için ayrı bir `venues` satırı oluşturur. Benzer eski kayıtlar ayrı kalır. Fotoğraf ve RAG bağlantıları mevcut değerlendirme kimliğini kullanmaya devam eder. Kimlik alanları, mevcut sorgular ve eski API yanıtları için değerlendirmede de tutulur. Tek değerlendirmeli bir mekanın kimlik değişikliği iki satıra aynı işlemde yazılır. Yeni API kayıtları daima bir mekana bağlanır. Eski doğrudan yazımlarla uyumlu olarak boş `venue_id` bağımsız bir değerlendirme anlamına gelir.

Veritabanı dolu `(venue_id, reviewer_id)` çiftini benzersiz tutar. Geçiş mevcut `created_by` bilgisini değerlendirene kopyalar. Eski sahipsiz satırlara geçişte ayrı işaret konur. Ortam yöneticisi veya bearer erişimiyle geçişten sonra oluşturulan kayıtlar işaretsiz kalır.

Üretim geçişinden sonra, Mert’in doğrulanmış ve aktif veritabanı admin hesabının e-postasını kullanarak `backend` dizininden `python -m app.attribute_legacy_evaluations <owner-email>` komutunu çalıştırın. Komut işaretli sahipsiz değerlendirmeleri tek işlemde günceller ve yeniden çalıştırılabilir. Orijinal denetim alanları ve tarihleri korunur. Hesap çözülemezse komut hata verir. Bu adımı Mert mevcut mekanlara yeni değerlendirme eklemeden önce uygulayın. Bir mekanda birden fazla değerlendirme veya ayrı bir eski sahip ataması varsa downgrade işlemi durur.

## Foundation’dan geçiş

`0002_place_mvp`, `place_type` alanını `category` olarak yeniden adlandırır ve güncel değerlendirme alanlarını ekler. Mevcut bir mekan için en yeni ziyaret, tarih ve ardından ziyaret kimliğinin azalan sırasıyla seçilir. Son ziyaretin tarihi, varsa puanı ve yorumu mekan satırına taşınır. Aynı mekan için eski ziyaret ve değerlendirme satırları korunur.

Önceden şehir veya adres tutulmadığı için eski kayıtlarda bu alanlar boş bırakılır. Eski bir mekanın genel erişime açılması için admin şehir, adres, puan ve ziyaret tarihi alanlarını tamamlayıp mekanı yayınlar. Yeni mekan oluştururken API bu dört alanı zorunlu kılar.

Ziyaret fotoğraflarına ilgili mekanın kimliği eklenir. Önceki depolama anahtarı ve ziyaret bağlantısı korunur. Eski medya adresi otomatik türetilmez.

`users`, `visits`, `reviews`, `ratings`, `review_chunks` ve `embedding_jobs` Foundation’dan korunur. MVP bu tablolara içerik yazmaz. pgvector uzantısı korunur. Önceki şemaya dönüş sırasında yeni alanlarda veri kaybı algılanırsa migration geri dönüşü durdurur.

## Yarım puana geçiş

`0003_half_step_rating`, `places.overall_rating` alanını `SMALLINT` türünden `NUMERIC` türüne dönüştürür. Mevcut tam puanlar ve `NULL` değerleri korunur. Yarım puan içeren bir kayıt varsa migration önceki şemaya dönüşü durdurur.

## Yayın durumu ve galeri sırası

`0004_admin_places`, daha önce public erişime uygun olan mekanları `published`, eksik mekanları `draft` olarak işaretler. Önceki şema gerekli alanları tamamlanmış taslakları public erişime açacağı için bu kayıtlar varken migration geri dönüşü durdurur. Galeri `position` ve ardından `id` ile sıralanır. Var olan fotoğraflar aynı başlangıç pozisyonuyla eski kimlik sırasını korur. Yerel depolama kodu dosyaları ayrı bir klasörde tutar. Galeri satırları veya mekan silindiğinde ilgili yerel dosyalar veritabanı işlemi başarıyla tamamlandıktan sonra kaldırılır.

## RAG parçaları ve kaynakları

```mermaid
erDiagram
    PLACES ||--o{ VISITS : ziyaret
    VISITS ||--o| REVIEWS : tarihsel_degerlendirme
    REVIEWS o|--o{ REVIEW_CHUNKS : tarihsel_kaynak
    PLACES o|--o{ REVIEW_CHUNKS : guncel_kaynak
```

`0005_rag_foundation`, `review_chunks` satırlarına tam olarak bir kaynak bağlar.

| Kaynak | Referans | Parça sırası |
| --- | --- | --- |
| Tarihsel değerlendirme | `review_id` → `reviews.body`. Mekan `visits.place_id` üzerinden bulunur. | `review_id, position` benzersizdir. |
| Güncel değerlendirme | `place_id` ve `source_field = 'short_review'` → `places.short_review`. | `place_id, source_field, position` benzersizdir. |

`content`, kaynak alanındaki birebir metin parçasıdır. `position` sıfır tabanlıdır. Kaynak silinirse parçaları zincirleme silinir. `source_fingerprint`, embedding’in üretildiği tam kaynak metnin UTF-8 baytlarının 32 baytlık SHA-256 özetidir. Aramada parmak izi canlı kaynakla eşleşmeli ve `content` aynı kaynakta birebir bulunmalıdır. Kaynak değiştiğinde eski parçalar yeniden indekslenene kadar arama dışı kalır. Eski satırların kaynak sürümü doğrulanamadığı için migration bunları parmak izi olmadan korur. Bu satırlar yeniden indekslendikten sonra aramaya katılır.

Embedding modeli henüz seçilmediği için pgvector `embedding` sütununun boyutu bu aşamada bilinçli olarak sabitlenmedi. `embedding_model` model yapılandırmasının sürümlü kimliğidir ve B-tree ile indekslenir. İki alan birlikte doldurulur ya da boş bırakılır. Repository yazarken vektörü normalize eder. Arama yalnızca sorguyla hem model kimliği hem vektör boyutu eşleşen geçerli vektörleri karşılaştırır ve saklı vektörleri karşılaştırma sırasında normalize eder. Üretim vektör indeksi stratejisi model seçildikten sonra belirlenecek. Gerekirse bir sonraki migration sütunu sabit boyutlu `vector(n)` türüne geçirip modele uygun indeksi ekleyebilir.

Migration eski yorum parçalarını ve `embedding_jobs` kayıtlarını korur. Güncel mekan parçaları bulunduğunda geri dönüş bu satırları korumak için durur. `0005 → 0004 → 0005` geçişi tarihsel parçaları ve vektörlerini korur, ancak parmak izlerini kaldırır. Parmak izini kaybeden satırlar yeniden indekslenene kadar semantik arama dışında kalır. `vector` uzantısı `0001_initial_schema` tarafından etkinleştirilir. Compose PostgreSQL 17 ve pgvector 0.8.7 içeren imajı kullanır.
