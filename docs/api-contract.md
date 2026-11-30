# API sözleşmesi

## Çalışan uç nokta

`GET /health` kimlik bilgisi ve istek gövdesi gerektirmez. FastAPI çalışıyorsa HTTP 200 ve `application/json` döner.

```json
{"status":"ok"}
```

Bu uç nokta süreç canlılığını ölçer. OpenAPI şeması `/openapi.json`, etkileşimli dokümantasyon `/docs` adresindedir.

## Planlanan içerik sözleşmesi

Bu bölüm sonraki aşama için taslaktır. Uç noktalar uygulandıkça örnekler ve OpenAPI birlikte güncellenir. JSON alanları `snake_case`, kimlikler pozitif tamsayı ve ziyaret tarihi `YYYY-MM-DD` biçimindedir.

| Yöntem | Yol | Başarı yanıtı |
| --- | --- | --- |
| GET | `/api/v1/places` | 200, `{items: Place[], limit: number, offset: number}` |
| GET | `/api/v1/places/{place_id}` | 200, `PlaceDetail` |
| POST | `/api/v1/admin/places` | 201, `Place` |
| POST | `/api/v1/admin/places/{place_id}/visits` | 201, `Visit` |
| PUT | `/api/v1/admin/visits/{visit_id}/review` | İlk kayıtta 201, güncellemede 200, `Review` |
| PUT | `/api/v1/admin/visits/{visit_id}/rating` | İlk kayıtta 201, güncellemede 200, `Rating` |

**Listeleme.** `district` ve `place_type` isteğe bağlı ve tam eşleşmeli filtrelerdir. Birlikte gönderildiklerinde ikisi de uygulanır. Sıra `id` artandır. `limit` varsayılanı 20, aralığı 1–100. `offset` varsayılanı 0 ve negatif olamaz. Sonuç yoksa `items` boş dizidir.

**Yanıt tipleri**

| Tip | Alanlar |
| --- | --- |
| `Place` | `id`, `name`, `district`, `place_type` |
| `PlaceDetail` | `Place` alanlarına ek olarak `photos: Photo[]` ve `visits: Visit[]`. Bu seviyedeki fotoğraflar doğrudan mekana ait. Ziyaretler `visited_on` ve ardından `id` azalan sırada. |
| `Visit` | `id`, `place_id`, `visited_on`, `review: Review \| null`, `rating: Rating \| null`, `photos: Photo[]` |
| `Review` | `id`, `body` |
| `Rating` | `id`, `score` |
| `Photo` | `id`, `url` (istemcinin yükleyebildiği HTTP(S) adresi), `caption` (metin veya `null`) |

```json
{
  "id": 1,
  "name": "Örnek Kafe",
  "district": "Kadıköy",
  "place_type": "kafe",
  "photos": [],
  "visits": [
    {
      "id": 12,
      "place_id": 1,
      "visited_on": "2026-09-20",
      "review": {"id": 8, "body": "Sabah sakin, filtre kahvesi dengeli."},
      "rating": {"id": 7, "score": 4},
      "photos": []
    }
  ]
}
```

**Yönetim istekleri.** Mekan oluşturma isteği için `name`, `district` ve `place_type` zorunlu, baştaki ve sondaki boşluklar temizlendikten sonra dolu metinlerdir. Üst sınırlar sırasıyla 200, 120 ve 80 karakterdir. Ziyaret oluşturma isteği `visited_on` alanını alır. Yeni ziyaretin `review` ve `rating` alanları `null`, `photos` alanı boş dizidir. Yazma uç noktaları admin yetkilendirmesiyle birlikte açılır.

Değerlendirme isteği boş olmayan bir `body`, puan isteği 1–5 arası tam sayı `score` alır. Sunucu yeni değerlendirmenin yazarını oturumdan belirler. Sonraki PUT isteği aynı ziyaretin ilgili kaydını mevcut kimliğiyle günceller.

**Hatalar.** Kaynak bulunamazsa 404 ve `{"detail":"Place not found"}` gibi bir yanıt döner. Geçersiz girdi FastAPI biçiminde 422 döner ve `detail` bir hata dizisidir. Yönetim uç noktalarında kimlik bilgisi yoksa veya geçersizse 401, kimlik geçerli ama yetki yetersizse 403 döner.

**İç sınır.** Fotoğraf depolama anahtarı, yazarın dahili kimliği, değerlendirme parçaları, vektörler ve iş durumları genel yanıtlara dahil edilmez. İleride kaynaklı öneriler için `place_id`, `visit_id`, `review_id` ve kısa değerlendirme alıntısı temel alınabilir.
