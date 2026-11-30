# Veri modeli

MVP’nin güncel içeriği `places` ve `photos` tablolarında tutulur. Kimlikleri PostgreSQL üretir.

```mermaid
erDiagram
    PLACES ||--o{ PHOTOS : galeri
```

| Tablo | Alanlar ve kurallar |
| --- | --- |
| `places` | `id`, `name`, `city`, `district`, `address`, `category`, `overall_rating`, `short_review`, `pros`, `cons`, `last_visit_date`, `status`, `created_at`, `updated_at`. Puan `NUMERIC` türündedir. Veritabanı 1.0–5.0 aralığını, 0.5 adımını ve `draft` / `published` durumlarını doğrular. Eski kayıtlarda puan `NULL` olabilir. Yorum, artılar ve eksiler isteğe bağlı metinlerdir. |
| `photos` | `id`, zorunlu ve indeksli `place_id`, `url`, `storage_key`, `position`, isteğe bağlı `caption` ve eski satırları koruyan `visit_id`. En az bir fotoğraf referansı gerekir. Yüklenen görseller için depolama anahtarı saklanır. Mekan silindiğinde galeri satırları zincirleme silinir. |

Mekan satırı güncel değerlendirmedir. Tekrar ziyaret, aynı satırın tarihini ve değişen alanlarını günceller. Zaman damgaları saat dilimli, ziyaret tarihi takvim günüdür. API bir mekan ve galeri değişikliğini tek işlemde yazar.

## Foundation’dan geçiş

`0002_place_mvp`, `place_type` alanını `category` olarak yeniden adlandırır ve güncel değerlendirme alanlarını ekler. Mevcut bir mekan için en yeni ziyaret, tarih ve ardından ziyaret kimliğinin azalan sırasıyla seçilir. Son ziyaretin tarihi, varsa puanı ve yorumu mekan satırına taşınır. Aynı mekan için eski ziyaret ve değerlendirme satırları korunur.

Önceden şehir veya adres tutulmadığı için eski kayıtlarda bu alanlar boş bırakılır. Eski bir mekanın genel erişime açılması için admin şehir, adres, puan ve ziyaret tarihi alanlarını tamamlayıp mekanı yayınlar. Yeni mekan oluştururken API bu dört alanı zorunlu kılar.

Ziyaret fotoğraflarına ilgili mekanın kimliği eklenir. Önceki depolama anahtarı ve ziyaret bağlantısı korunur. Eski medya adresi otomatik türetilmez.

`users`, `visits`, `reviews`, `ratings`, `review_chunks` ve `embedding_jobs` Foundation’dan korunur. MVP bu tablolara içerik yazmaz. pgvector uzantısı korunur. Önceki şemaya dönüş sırasında yeni alanlarda veri kaybı algılanırsa migration geri dönüşü durdurur.

## Yarım puana geçiş

`0003_half_step_rating`, `places.overall_rating` alanını `SMALLINT` türünden `NUMERIC` türüne dönüştürür. Mevcut tam puanlar ve `NULL` değerleri korunur. Yarım puan içeren bir kayıt varsa migration önceki şemaya dönüşü durdurur.

## Yayın durumu ve galeri sırası

`0004_admin_places`, daha önce public erişime uygun olan mekanları `published`, eksik mekanları `draft` olarak işaretler. Önceki şema gerekli alanları tamamlanmış taslakları public erişime açacağı için bu kayıtlar varken migration geri dönüşü durdurur. Galeri `position` ve ardından `id` ile sıralanır. Var olan fotoğraflar aynı başlangıç pozisyonuyla eski kimlik sırasını korur. Yerel depolama kodu dosyaları ayrı bir klasörde tutar. Galeri satırları veya mekan silindiğinde ilgili yerel dosyalar veritabanı işlemi başarıyla tamamlandıktan sonra kaldırılır.
