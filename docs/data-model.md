# Veri modeli

Aşağıdaki sekiz tablo SQLAlchemy modelinde ve ilk Alembic migration’ında tanımlıdır. Kimlikler veritabanının ürettiği tam sayılardır.

```mermaid
erDiagram
    USERS ||--o{ REVIEWS : yazar
    PLACES ||--o{ VISITS : icerir
    VISITS ||--o| REVIEWS : degerlendirme
    VISITS ||--o| RATINGS : puan
    PLACES o|--o{ PHOTOS : mekan_fotografi
    VISITS o|--o{ PHOTOS : ziyaret_fotografi
    REVIEWS ||--o{ REVIEW_CHUNKS : parcalar
    REVIEW_CHUNKS ||--o| EMBEDDING_JOBS : is
```

| Kavram | Tablo | Alanlar ve kurallar |
| --- | --- | --- |
| Admin/User | `users` | `id`, `display_name` (en fazla 120 karakter). İçerik yazarının kaydı. Kimlik doğrulaması ve yetkilendirme ayrı bir aşamadır. |
| Place | `places` | `id`, `name` (200), `district` (120), `place_type` (80). Aynı isimli mekanlar bulunabileceği için isim benzersizliği uygulanmaz. Mekan türü metin olarak tutulur. |
| Visit | `visits` | `id`, `place_id`, `visited_on` (takvim günü). Mekana birden çok ziyaret kaydedilebilir. |
| Review | `reviews` | `id`, `visit_id` (benzersiz), `author_id`, `body`. Ziyaret başına en fazla bir yazılı değerlendirme. |
| Rating | `ratings` | `id`, `visit_id` (benzersiz), `score` (1–5 arası tam sayı). Puan ve metin birbirinden bağımsız kaydedilebilir. |
| Photo | `photos` | `id`, `place_id` veya `visit_id`, `storage_key` (benzersiz), `caption` (isteğe bağlı). Veritabanı tam bir sahip zorunlu kılar. Ziyaret fotoğrafının mekanı ziyaret üzerinden bulunur. |
| ReviewChunk | `review_chunks` | `id`, `review_id`, `position` (sıfır tabanlı), `content`, `embedding`, `embedding_model`. Konum değerlendirme içinde benzersizdir. Vektör ve model bilgisi birlikte boş veya birlikte doludur. |
| EmbeddingJob | `embedding_jobs` | `id`, `review_chunk_id` (benzersiz), `status`, `attempt_count`, `last_error` (isteğe bağlı), `created_at` (saat dilimli). Başlangıç durumu `pending`, deneme sayısı `0`. |

## İlişkiler ve silme

Mekan veya ziyaret silindiğinde bağımlı içerik kayıtları veritabanında zincirleme silinir. Bir değerlendirme silindiğinde parçaları ve onların işleri de silinir. Yazılı değerlendirmesi olan bir yazarın silinmesini yabancı anahtar engeller. Fotoğraf satırı silindiğinde dosya yaşam döngüsü, ileride eklenecek depolama katmanının sorumluluğundadır.

## RAG için ayrılan alanlar

Parçanın `review_id` alanı kaynak değerlendirmeye, oradan da ziyaret ve mekana ulaşmayı sağlar. Vektör sütunu boyutsuz ve isteğe bağlıdır. Model seçilince boyut, uzaklık ölçüsü, indeks ve değerlendirme değiştiğinde parçaların yenilenmesi birlikte ele alınır.

İş tablosu `pending`, `processing`, `completed` ve `failed` değerlerini kabul eder. İleride bir iş `pending → processing → completed/failed` akışını izleyebilir. Yeniden deneme aynı satır üzerinden yürütülebilir. Şema izin verilen durumları ve negatif olmayan deneme sayısını korur. Geçişler ve eşzamanlı iş sahiplenme kuralları işleyiciyle birlikte belirlenecek.
