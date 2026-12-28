# Mekan Asistanı API sözleşmesi

Hosted modelin planı doğrulandığında backend `success` döner. Model kullanılamıyorsa 503 döner, tahmine dayalı yanıt üretilmez.

V1 için **`POST /api/v1/assistant/chat`** yeterli. Bir çağrı bir kullanıcı mesajını işler ve tek JSON yanıtı döndürür. Widget konuşmayı sekme oturumunda tutar. Backend her istekte gönderilen sınırlı bağlamı okur, önceki sonuçlarla ilgili referansları güncel public veriye karşı çözer ve yalnızca doğrulanmış kaynaklardan yanıt oluşturur.

İstek ve yanıt UTF-8 JSON kullanır. Uç nokta public ve same-origin kullanıma açıktır. Konuşma başlatma, geçmiş okuma veya oturum silme için ayrı uç nokta gerekmez. Yanıtlar `Cache-Control: no-store` taşır. Sözleşme mevcut `/api/v1` alanında ve var olan mekan detay rotasıyla çalışır. [Mevcut API sözleşmesi](api-contract.md)

## 1. İstek

Widget ilk turda `{"message":"Kadıköy’de sakin kahve içilecek bir yer arıyorum.","conversation":{}}` gönderir. Sonraki istekte son başarılı yanıttaki `conversation` nesnesini olduğu gibi gönderir. Eski istemciler `conversation` göndermeden son üç turu `history` ile iletebilir.

| Alan | Sözleşme |
| --- | --- |
| `message` | Zorunlu metin. Çevresindeki boşluklar temizlendikten sonra 1–500 Unicode karakteri. |
| `conversation` | İsteğe bağlı. İlk turda boş nesne, sonraki turlarda önceki yanıttaki nesne. Verildiğinde `history` kullanılmaz. |
| `history` | Varsayılan `[]`. En eski tur önce, en yeni tur sonda. En fazla son **3 tamamlanmış tur**. Şu anki mesaj yalnızca `message` alanında yer alır. |
| `history[].user_message` | Önceki tamamlanmış turun kullanıcı metni. Mesajla aynı sınır. |
| `history[].filters` | Varsayılan `{}`. Önceki yanıttaki uygulanmış filtrelerin yalnızca anahtar ve değerleri. `district` en fazla 120, `category` en fazla 80 karakter. Değerler verilirse trim sonrası boş olamaz. |
| `history[].exact_scores` | İsteğe bağlı. Tam eşitlik uygulanan alt puan anahtarları. |
| `history[].score_filters` | İsteğe bağlı. Önceki yanıttan alınan puan tercihleri. Anahtarlar `taste_score`, `price_score`, `atmosphere_score`, `location_score` ve değerler 1–5 aralığında 0,5 adımlı JSON sayılarıdır. |
| `history[].venue_ids` | Varsayılan `[]`. Önceki yanıtta gösterilen en fazla 3 benzersiz mekan kimliği, kart sırasıyla. JSON tamsayısı, aralık 1–2.147.483.647. |

Bir history kaydı bir kullanıcı mesajı ve önceki asistan yanıtının bağlam özetidir. Alanın kendisi rolü belirler. Asistanın serbest metni, alıntılar, adlar ve mekan puanları tekrar gönderilmez. `role`, `conversation_id`, `session_id`, `locale` ve istemci metadata alanlarına V1’de ihtiyaç yoktur. Ürün dili sabit Türkçedir. Bilinmeyen alanlar 422 ile reddedilir. Eski `history[].filters` ipuçları için boş değer yerine ilgili anahtar atlanır.

## 2. Çok turlu konuşma ve plan

1. Widget son başarılı yanıttaki `conversation` nesnesini değiştirmeden geri gönderir. Hata veya iptal bu nesneyi değiştirmez. Yeni sohbet boş nesneyle başlar. Nesnenin içeriği istemci için kapalıdır.
2. `conversation.turns` son 6 turun kullanıcı metnini (en fazla 240 karakter), işlem türünü ve gösterilen kartları taşır. `filters` geçerli koşulların tamamıdır. `reference_ids` son gösterilen kartlar, `seen_venue_keys` sohbette gösterilen fiziksel mekanlardır. Eski sekmelerin gönderdiği `search` okunur, geri döndürülmez. `history` gönderen istemciler de desteklenir.
3. Her mesaj tek model çağrısı yapar. Model yayınlanmış kataloğu, konuşmayı ve filtreleri alır. İşlem türünü, bu mesajdan sonra geçerli filtrelerin tam listesini, mekan kimliklerini ve yorum cümlelerinin numaralarını döndürür. Kullanıcının göreceği metni yazmaz.
4. Filtreleri, hariç tutmaları, puan koşullarını ve sıralamayı backend uygular. Modelin seçtiği mekan filtreye uymuyorsa gösterilmez. Yoruma dayalı öneri için yayındaki bir cümle zorunludur.
5. Model yanıtından sonra katalog yeniden okunur. Bu sırada yayından kalkan mekan veya değişen cümle kullanılmaz.
6. Bozuk plan aynı süre bütçesi içinde bir kez yeniden istenir. Zaman aşımı ve günlük kota reddi yeniden denenmez.
7. Yorumların toplamı 60.000 karakteri aşarsa hangi yorumların gönderileceğini pgvector araması seçer. Puan ve temel alanlar her zaman gönderilir.

## 3. Yanıt durumları

Her 200 yanıtta `status`, `answer`, `applied_filters` ve `sources` bulunur. `conversation` ile başlayan istemci her 200 yanıtta güncel konuşma durumunu alır. Ek `score_filters` alanı, uygulanan alt puan değerlerini veya `null` taşır. `exact_scores`, tam eşitlik uygulanan boyutları belirtir. Diğer boyutlarda değer alt sınırdır. `answer` ekranda doğrudan okunabilecek Türkçe düz metindir. Frontend görünümü `status` ile seçer.

| HTTP | `status` veya `error.code` | Anlam ve frontend davranışı |
| --- | --- | --- |
| 200 | `success` | Plan doğrulandı. Yanıt metni ve 1–3 kart. Alıntı varsa yanıt metninde de yer alır. |
| 200 | `insufficient_evidence` | Uygun kayıtlar var ama güvenilir kanıt yetersiz veya konuşma referansı eksik. Açıklama ya da netleştirme sorusunu göster. Kart dizisi boş. |
| 200 | `retrieval_only` | Önceki sürümlerin durumu. Güncel backend döndürmez, istemciler uyumluluk için destekler. |
| 200 | `no_matching_venue` | Etkin ilçe, kategori, puan, yayın ve varsa takip adayları koşullarından sonra SQL kümesi boş. Yanıt metni etkin puan ölçütlerini belirtir. Kart dizisi boş. |
| 422 | `validation_error` | Geçersiz veya bozuk JSON, boş/geçersiz mesaj, alan ya da tip uyuşmazlığı. Mesaj taslağını koru. |
| 413 | `payload_too_large` | Gövde byte sınırını aşıyor. Metni kısaltma uyarısı göster. |
| 415 | `unsupported_media_type` | İstek JSON olarak gönderilmedi. |
| 429 | `rate_limited` | İstek sıklığı aşıldı. `Retry-After` süresini bekle. |
| 503 | `assistant_unavailable` | Hosted model, veritabanı veya işlem kapasitesi geçici olarak yok. Kullanıcıya yeniden deneme seçeneği ver. |
| 500 | `internal_error` | Beklenmeyen sunucu hatası. Genel hata metnini göster. |

Yorumlar isteği doğrulamıyorsa `insufficient_evidence`, model çalışamıyorsa 503 döner. Bu ayrım sayesinde sistem arızası kanıtsızlık gibi görünmez. Rate limit ve geçici kullanılamama için HTTP durumları ve `Retry-After` başlığı kullanılır. [RFC 6585 §4](https://www.rfc-editor.org/rfc/rfc6585#section-4) · [RFC 9110 §15.6.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.6.4)

`applied_filters` daima bir dizi. En fazla bir `district` ve bir `category`, bu sırayla. Her öğede backend’in katalogdan çözdüğü `value` ve sabit kullanıcı etiketi `label` bulunur. Örneğin `{"type":"district","label":"İlçe","value":"Kadıköy"}`. Filtre yoksa `[]`. Frontend göstergeleri bu alanlardan render eder.

### Başarılı yanıt

```json
{
  "status": "success",
  "answer": "Yorumlara göre şunu önerebilirim 👇\nKıyı Kahve · “Laptopla iki saat rahatça çalıştım.”",
  "applied_filters": [{"type": "district", "label": "İlçe", "value": "Kadıköy"}],
  "sources": [
    {
      "venue_id": 12,
      "name": "Kıyı Kahve",
      "url": "/mekanlar/12",
      "rating": 4.5,
      "category": "Kafe",
      "district": "Kadıköy",
      "cover_photo_url": "/api/v1/places/12/photos/51",
      "source_type": "short_review",
      "snippet": "Laptopla iki saat rahatça çalıştım."
    }
  ]
}
```

### Yetersiz kanıt

```json
{
  "status": "insufficient_evidence",
  "answer": "Kadıköy’de priz erişimi hakkında yeterli değerlendirme bulamadım.",
  "applied_filters": [{"type": "district", "label": "İlçe", "value": "Kadıköy"}],
  "sources": []
}
```

### Eşleşen mekan yok

```json
{
  "status": "no_matching_venue",
  "answer": "Bu filtrelerle eşleşen bir mekan bulamadım.",
  "applied_filters": [
    {"type": "district", "label": "İlçe", "value": "Adalar"},
    {"type": "category", "label": "Kategori", "value": "Kafe"}
  ],
  "sources": []
}
```

### Hata gövdesi örnekleri

```json
{"status":"error","error":{"code":"validation_error","message":"Mesajın 1–500 karakter arasında olmalı."}}
```

```json
{"status":"error","error":{"code":"assistant_unavailable","message":"Mekan Asistanı şu anda kullanılamıyor. Biraz sonra tekrar deneyebilirsin."}}
```

Non-2xx hata gövdesinde yalnızca `status: error` ve `error: {code, message}` bulunur. Bu gövde endpoint’e özeldir. Diğer public/admin uç noktalarının hata sözleşmesi kendi biçimini kullanır. Proxy veya ağ hata gövdesi okumaya izin vermezse frontend yerel genel hata metnini gösterir.

## 4. Kaynak kartı ve grounding

| Alan | Kural |
| --- | --- |
| `venue_id`, `name`, `url` | Kimlik ve ad, fiziksel mekan için seçilen güncel public değerlendirmeden gelir. Geriye uyumluluk için `venue_id` ve `/mekanlar/{venue_id}` bağlantısı değerlendirme kimliğini kullanır. |
| `rating`, `category`, `district` | Aynı güncel public kayıttan alınır. `rating` mevcut `overall_rating` değeridir ve JSON sayısıdır. Kullanıcı sorgusuna göre üretilen bir puan değildir. |
| `cover_photo_url` | Ana görsel için public galerinin ilk kullanılabilir URL’si veya `null`. Mevcut public fotoğraf rotası ve geçerli HTTP(S) medya adresleri kullanılabilir. URL’yi model seçmez. |
| `source_type`, `snippet` | `short_review` ve `historical_review` kartlarında `snippet`, canlı kaynaktan 1–320 karakterlik birebir alıntıdır. `venue_metadata` kartları yalnız doğrulanmış mekan alanlarını içerir ve `snippet` boş olur. |

Mekan başına bir kart, cevap başına en fazla **3 farklı mekan**. Aynı fiziksel mekanın değerlendirmeleri tek sonuçta gruplanır, puanları birleştirilmez. `sources` sırası öneri sırasıdır. Alıntı aynı yorumdan bitişik olmayan cümleler içeriyorsa araları `[…]` ile gösterilir.

Koşullar `>=`, `>`, `=`, `<=`, `<` ile her puana uygulanabilir. `score_filters` ve `exact_scores` yalnızca `>=` ve `=` koşullarını bildirir. Diğer koşullar eşleşme bulunamadığında yanıt metninde yazar.

## 5. Pydantic model taslağı

Taslak alanları ve invariant’ları tanımlar. Request modellerinde sıkı tip denetimi ve `extra=forbid`. Response modeli `status` ile ayrışan varyantlardan oluşur ve OpenAPI’de HTTP kodlarına göre belgelenir.

| Model | Alanlar ve invariant |
| --- | --- |
| `ChatRequest` | `message: MessageText`, `history: list[HistoryTurn]` varsayılan boş, azami 3. |
| `HistoryTurn` | `user_message: MessageText`, `filters: HistoryFilters` varsayılan boş, isteğe bağlı `score_filters`, `venue_ids: list[VenueId]` varsayılan boş, azami 3 benzersiz değer. |
| `HistoryFilters` | `district?: DistrictText`, `category?: CategoryText`. Alan yoksa filtre ipucu yok. |
| `AppliedFilter` | `type: district veya category`, `label: İlçe veya Kategori`, `value: str`. Türkçe etiket türe göre sabit. |
| `SourceCard` | `venue_id: VenueId`, `name: str`, `url: relative path`, `rating: number`, `category: str`, `district: str`, `cover_photo_url: str veya null`, `source_type: SourceType`, `snippet: SnippetText`. |
| `ChatResult` | `status: ResultStatus`, `answer: AnswerText`, `applied_filters: list[AppliedFilter]`, `sources: list[SourceCard]`. Success ve retrieval-only için 1–3 kart. Diğer iki sonuç için boş. Her kart kimliği benzersiz. |
| `ChatErrorResponse` | `status: error`, `error: ChatError`. |
| `ChatError` | `code: ErrorCode`, `message: str`. Kullanıcıya gösterilebilir sabit metin. |

`ResultStatus` değerleri `success`, `insufficient_evidence`, `retrieval_only`, `no_matching_venue`. `ErrorCode` değerleri `validation_error`, `payload_too_large`, `unsupported_media_type`, `rate_limited`, `assistant_unavailable`, `internal_error`. `SourceType` değerleri `short_review` ve `historical_review`. `AnswerText` trim sonrası 1–1.200 karakter. Üst sınırlar karakter adedidir. Gövde limiti ayrı olarak byte cinsinden uygulanır.

## 6. Validation ve işlem sınırları

- **Gövde ve alanlar.** En fazla **16 KiB** JSON gövdesi. Hem bildirilen boyut hem gerçekten okunan byte sayısı parse öncesinde denetlenir. Trim sonrası boş mesaj, fazladan history turn ve geçersiz ID inference’a girmeden reddedilir. Python ve frontend karakter sayımını Unicode code point bazında tutar.
- **Model kapasitesi.** IP başına dakikada 10 istek ve toplam günlük sınır uygulanır. Süreç başına en fazla 8 model çağrısı aynı anda çalışır, fazlası 503 alır. Bir isteğin model süresi `RAG_HOSTED_LLM_TIMEOUT_SECONDS` ile sınırlıdır.
- **Girdi ve çıktı.** Kullanıcı mesajı, history ve alıntılar düz metin olarak render edilir. HTML, Markdown ve script çalıştırılmaz. Frontend React metin düğümü kullanır ve linkleri yalnızca doğrulanmış URL alanlarından oluşturur. Prompt içindeki metinler veri bölümünde tutulur. Prompt, SQL, yetki ve tool çağrısı kontrolü uygulama katmanından gelir. Filtreler ve kimlikler parametreli SQL ile kullanılır.
- **Kamusal kapsam.** Taslak veya eksik yayın kaydı, kullanıcı mesajı ve history ile açılamaz. Modelin admin erişimi, dış URL çağrısı veya DB yazma yetkisi yoktur. Embedding ve LLM, gerekli olduğunda Cloudflare Workers AI ile çalışır. Ayrı merkezi rate-limit altyapısı yerine mevcut servis kapasitesinden başlamak yeterlidir.

## 7. Frontend ve backend sorumlulukları

### Frontend

- Widget public uygulama kabuğunda durur. Mevcut breakpoint’ler başlangıç önerisidir. `>64rem` geniş ekranda sağ altta kompakt panel ilk açılışta açık, `>40rem` ve `≤64rem` aralığında launcher, `≤40rem` mobilde launcher’dan tam ekran sohbet. Kullanıcı kapattıysa yeniden açma kararı widget’a aittir. Yerleşim bilgisi API’ye gönderilmez. [Tasarım sistemi](design-system.md)
- Karşılama frontend’de bir defa gösterilir. Mesaj oluşturmaz ve backend history’sine girmez. Input placeholder metni de frontend’e aittir.

  **Selam, ben Mert 👋**\
  **Gittiğim ve değerlendirdiğim yerlerden sana öneriler sunabilirim. Nasıl bir yer arıyorsun?**

  **Örn. Sessiz, temiz ve ferah bir yer arıyorum.**

- Bekleme ve hata görünümünü yönetir, 200 yanıtta `status` ile balon ve kartları render eder. Hatalı istekte girilen metni korur. Yeni sohbet açıldıktan sonra önceki isteğin geç gelen yanıtı yeni konuşmaya eklenmez. Mobil panel kapandığında odak launcher’a döner. Desktop kompakt panel sayfayı kullanmaya izin verir.

### Backend

- Şema ve gövde doğrulaması, kapasite sınırı, konuşma bağlamını çözme, public SQL filtreleri, retrieval ve kanıt seçimi backend’e aittir.
- Loglar işlem türünü, deneme sayısını, süreyi, bitiş nedenini ve token sayılarını içerir. Mesajlar, yorumlar ve model çıktısı loglanmaz.

## 8. Versiyonlama ve uygulama planı

V1 kapsamı JSON request/response ve tek public chat uç noktasıdır. Streaming, konuşma hesabı veya DB tablosu, idempotency anahtarı, metadata alanları, debug skorları, dosya yükleme, istemciye açık araç çağrıları, prompt seçimi, admin sohbet ekranı ve çok dil desteği bu kapsamın dışında. İstemci ek yanıt alanlarını tolere eder ve tanımadığı durum için genel hata gösterir. Mevcut alanın anlamını veya zorunluluğunu değiştiren değişiklik yeni API versiyonu gerektirir. Enum genişletmeleri istemcinin durum eşlemesiyle birlikte değerlendirilir.

| İlerideki dosya | Sorumluluk |
| --- | --- |
| `backend/app/assistant/schemas.py` | Pydantic modelleri, durum ve hata enum’ları ve kaynak kartı. |
| `backend/app/assistant/router.py`, `backend/app/main.py` | Public route, endpoint’e özel hata eşlemesi, no-store ve uygulamaya bağlama. |
| `backend/app/assistant/catalogue.py` | Yayınlanmış katalog, numaralı cümleler ve filtreler. |
| `backend/app/assistant/planner.py` | Model talimatı, plan şeması ve tek yeniden deneme. |
| `backend/app/assistant/service.py` | Planın doğrulanması, yanıt metni, kartlar ve konuşma durumu. |
| `backend/app/rag/providers/llm/` | Cloudflare Workers AI istemcisi. |
| `backend/tests/test_assistant_contract.py` | HTTP durumları, history sınırı, sahte ID ile taslağa erişim, eski adayın elenmesi, kaynak eşlemesi ve model hataları. |
| `frontend/src/assistant-api.ts` | TypeScript request/response tipleri ve same-origin JSON çağrısı. |
| `frontend/src/assistant.tsx`, `frontend/src/assistant.css` | Widget, konuşma state’i, durum görünümleri, filtre göstergeleri, kaynak kartları ve responsive davranış. |
| `frontend/src/main.tsx`, `frontend/vite.config.ts` | Public kabuğa widget, geliştirme ve preview için `/api/v1/assistant` proxy yolu. |
