# API sözleşmesi

FastAPI OpenAPI şemasını `GET /openapi.json` ve Swagger arayüzünü `GET /docs` üzerinden sunar. `GET /health` veritabanı bağlantısından bağımsız olarak HTTP 200 ve `{"status":"ok"}` döner.

## Mekan uç noktaları

| Yöntem | Yol | Yetki | Başarı yanıtı |
| --- | --- | --- | --- |
| GET | `/api/v1/places` | Herkese açık | 200, `{items: Place[], limit: number, offset: number}` |
| GET | `/api/v1/places/{place_id}` | Herkese açık | 200, `Place` |
| GET | `/api/v1/admin/places` | Admin veya kapsamlı editör | 200, `{items: AdminPlace[], limit: number, offset: number}` |
| GET | `/api/v1/admin/places/{place_id}` | Admin veya kapsamlı editör | 200, `AdminPlace` |
| POST | `/api/v1/admin/places` | Admin veya editör | 201, `AdminPlace` |
| PATCH | `/api/v1/admin/places/{place_id}` | Admin veya kapsamlı editör | 200, `AdminPlace` |
| DELETE | `/api/v1/admin/places/{place_id}` | Admin | 204, boş gövde |
| POST | `/api/v1/admin/places/editor` | Admin veya editör | 201, `AdminPlace` |
| PATCH | `/api/v1/admin/places/{place_id}/editor` | Admin veya kapsamlı editör | 200, `AdminPlace` |
| POST | `/api/v1/admin/places/{place_id}/submit` | Taslağın sahibi olan editör | 200, `AdminPlace` |
| POST | `/api/v1/admin/places/{place_id}/approve` | Admin | 200, `AdminPlace` |
| POST | `/api/v1/admin/places/{place_id}/reject` | Admin | 200, `AdminPlace` |
| GET | `/api/v1/places/{place_id}/page` | Herkese açık, yayındaki değerlendirme | 200, detay ve aynı mekanın yayınlanmış değerlendirmeleri |
| GET | `/api/v1/places/catalogue` | Herkese açık, yayındaki mekanlar | 200, sayfalı katalog ve filtre seçenekleri |
| GET | `/api/v1/places/sitemap.xml` | Herkese açık, yayındaki değerlendirmeler | 200, XML |
| GET | `/api/v1/places/{place_id}/photos/{photo_id}` | Herkese açık, yayındaki mekan | 200, WebP veya doğrulanan önbellek için 304 |
| GET | `/api/v1/admin/places/{place_id}/photos/{photo_id}` | Admin veya kapsamlı editör | 200, WebP |

`POST /api/v1/admin/login` isteği `{username, password}` alır ve başarılı girişte 204 ile HttpOnly, SameSite=Strict çerezi döndürür. `GET /api/v1/admin/session` geçerli oturumda 204, diğer durumlarda 401 döndürür. `POST /api/v1/admin/logout` oturumu sonlandırır ve 204 döndürür. Giriş, çıkış ve çerezle yetkilendirilen yazma istekleri `X-Admin-Request: 1` başlığını gerektirir. Yerel API istemcileri, sunucuda yapılandırılmışsa mekan yönetimi için `Authorization: Bearer <token>` kullanabilir.

Veritabanı hesapları girişte `username` alanına e-posta adresini gönderir. E-posta küçük harfe dönüştürülerek eşleştirilir. Aktif admin ve editör hesapları oturum açabilir. Hesap yönetimi ve moderasyon admin yetkisi gerektirir. Veritabanı hesabının rolü ve aktif durumu her korumalı istekte kontrol edilir. Ortam değişkenleriyle tanımlanan yönetici girişi devam eder. Aynı e-posta için bir veritabanı hesabı varsa giriş yetkisini o hesap belirler.

`POST /api/v1/assistant/chat` herkese açık arama uç noktasıdır. İstek, kaynak kartları ve yanıt durumları Mekan Asistanı sözleşmesinde tanımlıdır. [Mekan Asistanı API sözleşmesi](assistant-api-contract.md)

## Mekan incelemesi

Editörler yalnızca kendi taslaklarını ve incelemeye gönderdikleri mekanları, fotoğrafları dahil, görebilir. Gönderilmiş mekanları admin düzenleyebilir. Editör `submit` ile taslağını `pending_review` durumuna geçirir. Admin `approve` ile yayımlar veya `reject` ile taslağa döndürür. Üç POST işlemi de gövdesizdir. Çerezli çağrılar mevcut `X-Admin-Request` ve `X-Place-Version` başlıklarını kullanır. Editör mekanları yalnızca onayla yayımlanır. Mevcut admin mekanları normal yazma akışını kullanmaya devam eder.

## Bir mekana birden fazla değerlendirme

| Yöntem | Yol | İstek ve yanıt |
| --- | --- | --- |
| POST | `/api/v1/admin/places/venue-candidates` | Mekan kimliğini alır ve 200 ile adayların dizisini döndürür. Her adayda `venue_id` bulunur. |
| POST | `/api/v1/admin/places/venues/{venue_id}/reviews` | Değerlendirme alanlarını alır ve 201 ile `AdminPlace` döndürür. |
| POST | `/api/v1/admin/places/venues/{venue_id}/reviews/editor` | Aynı değerlendirmeyi multipart biçiminde ve dosyalarla alır. |
| GET | `/api/v1/places/{place_id}/reviews` | 200 ile mekan kimliğini ve yayındaki `reviews` dizisini döndürür. Yoldaki değerlendirme de yayında olmalıdır. |

Aday sorgusu `name`, `city`, `district`, `address` ve `category` alır. İsim, şehir, ilçe ve adres Türkçe karakter, harf büyüklüğü, noktalama ve boşluk farklarına göre normalize edilir. Adreste Mahallesi ve Mah aynı kabul edilir. Kategori eşleşmesi adayları öne alır. Editörler yayındaki mekanları ve kendi taslak veya incelemedeki kayıtlarını aday olarak görür. Sonuç yoksa boş dizi döner.

Yeni mekan kaydetmeden önce aday sorgusunu çağırın. Kullanıcı bir adayı doğrularsa değerlendirmeyi o `venue_id` ile oluşturun. Mevcut oluşturma uç noktaları yeni fiziksel mekan oluşturur. Ekleme, veritabanı hesabıyla açılmış oturum gerektirir ve konum alanlarını mekandan alır. Aynı hesap aynı mekana yeniden değerlendirme eklerse 409 döner. Editörün eklediği değerlendirme olağan moderasyon akışına tabidir. Birden fazla değerlendirmesi olan mekanın kimlik alanlarını değerlendirme PATCH isteğiyle değiştirme girişimi 409 döndürür.

Genel liste, sayfalama öncesi her mekan için filtrelere uyan en eski yayındaki değerlendirmeyi gösterir. Mevcut liste ve detay alanları korunur. Yeni `reviews` dizisi her değerlendirme için mevcut değerlendirme sayfasına giden `detail_path`, `reviewer_label`, puanlar, yorum, artılar, eksiler, ziyaret tarihi ve fotoğrafları içerir. Fotoğraf girdileri URL, açıklama ve odaklama bilgisi taşır.

## Editör hesapları

Bu uç noktalar admin yetkisi gerektirir. Çerezle yapılan POST ve PATCH istekleri `X-Admin-Request: 1` başlığını kullanır.

| Yöntem | Yol | İstek ve yanıt |
| --- | --- | --- |
| GET | `/api/v1/admin/editors` | 200, aktif ve pasif editör hesaplarının dizisi |
| POST | `/api/v1/admin/editors` | `{display_name, email, password}` alır ve 201 ile aktif bir editör hesabı döndürür |
| PATCH | `/api/v1/admin/editors/{editor_id}` | `{is_active: boolean}` alır ve 200 ile güncel hesabı döndürür |

Hesap yanıtı `id`, `display_name`, `email`, `role`, `is_active` ve `created_at` alanlarını içerir. Yeni hesap parolası 12–512 karakter olmalıdır. E-posta çevresindeki boşluklar temizlenir ve küçük harfe çevrilir. Kayıtlı ya da ortam yöneticisine ayrılmış e-posta için 409 döner. Hedef bir editör hesabı değilse PATCH 404 döner.

Pasifleştirme mevcut oturumları iptal eder. Hesap tekrar etkinleştirilirse editör yeniden giriş yapar.

## Liste parametreleri

Her iki liste aynı parametreleri alır.

| Parametre | Anlamı |
| --- | --- |
| `q` | İsteğe bağlı, 1–200 karakter. İsim, şehir, ilçe, adres, kategori ve kısa yorumda büyük-küçük harf duyarsız alt dize araması. `%` ve `_` normal karakterlerdir. |
| `district` | İsteğe bağlı, 1–120 karakter. Büyük-küçük harf duyarsız tam eşleşme. |
| `category` | İsteğe bağlı, 1–80 karakter. Büyük-küçük harf duyarsız tam eşleşme. |
| `limit` | 1–100 arası, varsayılan 20. |
| `offset` | 0–2.147.483.647 arası, varsayılan 0. |

Sorgu metinlerinin çevresindeki boşluklar temizlenir. Arama ve filtreler birlikte gönderildiğinde tüm filtreler uygulanır. Sıralama `id` artandır. Eşleşme yoksa `items` boş dizidir.

## Yanıt biçimi

Liste elemanları ve detay yanıtı aynı `Place` biçimini kullanır.

```json
{
  "id": 12,
  "name": "Kıyı Kahve",
  "city": "İstanbul",
  "district": "Kadıköy",
  "address": "Sahil Sokak 12",
  "category": "Kafe",
  "overall_rating": 3.5,
  "short_review": "Sabah sakin.",
  "pros": "Filtre kahve",
  "cons": null,
  "last_visit_date": "2026-11-01",
  "created_at": "2026-11-02T08:00:00Z",
  "updated_at": "2026-11-02T08:00:00Z",
  "photos": [
    {"id": 51, "url": "https://example.com/cafe.jpg", "caption": "Salon"}
  ]
}
```

`AdminPlace`, `status` (`draft`, `pending_review` veya `published`) ile `created_by`, `updated_by`, `submitted_by`, `submitted_at`, `approved_by` ve `approved_at` alanlarını içerir. Hesap referansları kullanıcı kimlikleridir. Eski mekanlar ile ortam yöneticisi ve bearer token için eşlenmiş hesap kimliği yoksa ilgili alan `null` kalır. Eski kayıtlarda `city`, `address`, `overall_rating` ve `last_visit_date` boş olabilir. Public liste, detay ve yüklenen görseller yalnızca gerekli alanları tamamlanmış yayındaki mekanlar için erişilebilir. Yüklenen fotoğrafların `url` değeri erişime uygun API yolunu içerir. URL’si bulunmayan eski fotoğraf referansları `null` döner.

Mekan sayfası uç noktası `place` alanında seçili değerlendirme detayını, `reviews` alanında aynı mekanın yayınlanmış değerlendirmelerini döndürür. Seçili değerlendirme yayında değilse diğer değerlendirmeler de bu adres üzerinden erişilemez ve istek 404 döner.

Katalog uç noktası mevcut liste filtrelerine ek olarak `city` ve dört `min_*_score` parametresini kabul eder. Arama, ilçe ve kategori filtreleri temsilci seçilmeden önce, şehir ve puan filtreleri seçimden sonra uygulanır. `options` tüm yayındaki temsilcilerden alınan şehir, ilçe ve kategori birleşimlerini içerir. Birden fazla değerlendirmesi olan mekanların `reviews` dizisi tüm yayındaki değerlendirmeleri içerir. Tek değerlendirmeli kayıtlarda bilgiler kartın kendi alanlarında yer alır ve dizi boştur.

Site haritası ana sayfayı ve yayımlanmış her değerlendirme için ayrı bir adresi içerir. Fotoğraf uç noktasında isteğe bağlı `width` parametresi 320, 480, 640, 720, 800 veya 1200 değerini alır. Özgün dosya boyutu aşılmaz. Küçük resimlerde `If-None-Match` kontrolünden önce yayın durumu doğrulanır.

API, `overall_rating` değerini JSON sayısı olarak döndürür. `3.5` gibi değerler yanıtta aynen korunur.

## Yazma istekleri

- **POST** — `name` (200), `city` (120), `district` (120), `address` (500) ve `category` (80) boş olmayan metinlerdir. Baş ve son boşlukları temizlenir. `last_visit_date` geçerli bir `YYYY-MM-DD` tarihidir.
- **Puan** — `overall_rating` POST isteğinde zorunludur. POST ve PATCH isteklerinde 1.0 ile 5.0 arasında, uç değerler dahil, 0.5 adımlı bir JSON sayısı kabul edilir. `4` ve `4.5` geçerlidir. `0.5`, `3.2`, `5.5`, `"4"`, `true` ve `null` için API 422 döner.
- **İsteğe bağlı alanlar** — `short_review`, `pros` ve `cons` boş olmayan en fazla 2.000 karakterlik metin veya `null` alır. POST isteğinde `photos` atlanırsa boş galeri oluşturulur. Admin isteklerinde `status` atlanırsa kayıt `published`, editör isteklerinde ise `draft` olur. Admin formu yeni kayıtları varsayılan olarak `draft` gönderir.
- **Fotoğraf** — `photos` dizisi en fazla 30 öğe alır. `{url, caption?}` yeni bir HTTP(S) bağlantısı ekler. `{photo_id}` aynı mekana ait mevcut bir fotoğrafı ve kimliğini korur. Multipart uç noktaları ayrıca `{upload_index}` ile yeni dosyalara başvurur. Dizi sırası galeri sırasıdır. Tüm fotoğraf türlerinde `caption` isteğe bağlıdır. Mevcut fotoğrafta alan atlanırsa açıklama korunur, `null` gönderilirse temizlenir.
- **PATCH** — Gönderilmeyen alan korunur. `null` yalnızca `short_review`, `pros` ve `cons` alanlarını temizler. `photos` gönderilirse yalnızca dizideki öğeler belirtilen sırayla kaydedilir. `photos: []` galeriyi temizler.
- **Tekrar ziyaret** — Mevcut mekan kimliğine `PATCH` ile yeni `last_visit_date` ve değişen değerlendirme alanları gönderilir. `created_at` korunur ve kayıtta değişiklik yapıldığında `updated_at` yenilenir. Kimlikler ve zaman damgaları sunucu tarafından yönetilir. Bilinmeyen JSON alanları 422 döner.

Bulunamayan veya genel erişime hazır olmayan kayıtta 404 ve `{"detail":"Place not found"}` döner. Geçersiz istek 422 döner ve FastAPI’nin `detail` hata dizisini içerir.

Multipart isteklerde `place` alanı JSON metni, tekrarlanan `files` alanı ise dosyalardır. `upload_index` değerleri `files` listesindeki sıfır tabanlı sıralardır. Backend JPEG, PNG ve WebP dosyalarını doğrulayıp WebP olarak yazar. Dosya başına 8 MiB, 24 megapiksel ve 12.000 piksel kenar sınırı vardır. Multipart isteğinin toplam sınırı 48 MiB’dir.

## Semantik arama temeli

Semantik arama bu aşamada backend içi `semantic_search` hizmetidir. Mekan kaynak bağlantıları frontend’deki `/mekanlar/{place_id}` detay yolunu kullanır. [RAG veri akışı](architecture.md#rag-veri-akışı)
