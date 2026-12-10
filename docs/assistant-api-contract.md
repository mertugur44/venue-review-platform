# Mekan Asistanı API sözleşmesi

Doğrulanmış kaynaklar ve geçerli bir model planı olduğunda backend `success` döner. Üretim kapalıysa veya plan kullanılamıyorsa doğrulanmış kartlar `retrieval_only` olarak döner. Backend süreç başına bir generation işi kabul eder. IP bazlı istek sınırı dağıtımda ters proxy üzerinden uygulanabilir.

V1 için **`POST /api/v1/assistant/chat`** yeterli. Bir çağrı bir kullanıcı mesajını işler ve tek JSON yanıtı döndürür. Widget konuşmayı sekme oturumunda tutar. Backend her istekte gönderilen sınırlı bağlamı okur, önceki sonuçlarla ilgili referansları güncel public veriye karşı çözer ve yalnızca doğrulanmış kaynaklardan yanıt oluşturur.

İstek ve yanıt UTF-8 JSON kullanır. Uç nokta public ve same-origin kullanıma açıktır. Konuşma başlatma, geçmiş okuma veya oturum silme için ayrı uç nokta gerekmez. Yanıtlar `Cache-Control: no-store` taşır. Sözleşme mevcut `/api/v1` alanında ve var olan mekan detay rotasıyla çalışır. [Mevcut API sözleşmesi](api-contract.md)

## 1. İstek

İlk tur için `{"message":"Kadıköy’de sakin kahve içilecek bir yer arıyorum."}` yeterlidir. Bir önceki turda iki mekan gösterilmişse takip isteği şu biçimdedir. Kimlikler ve mekan adları bu belgedeki örneklere aittir.

```json
{
  "message": "Bunlardan hangisi çalışmak için daha iyi?",
  "history": [
    {
      "user_message": "Kadıköy’de sakin kahve içilecek bir yer arıyorum.",
      "filters": {"district": "Kadıköy"},
      "venue_ids": [12, 27]
    }
  ]
}
```

| Alan | Sözleşme |
| --- | --- |
| `message` | Zorunlu metin. Çevresindeki boşluklar temizlendikten sonra 1–500 Unicode karakteri. |
| `history` | Varsayılan `[]`. En eski tur önce, en yeni tur sonda. En fazla son **3 tamamlanmış tur**. Şu anki mesaj yalnızca `message` alanında yer alır. |
| `history[].user_message` | Önceki tamamlanmış turun kullanıcı metni. Mesajla aynı sınır. |
| `history[].filters` | Varsayılan `{}`. Önceki yanıttaki uygulanmış filtrelerin yalnızca anahtar ve değerleri. `district` en fazla 120, `category` en fazla 80 karakter. Değerler verilirse trim sonrası boş olamaz. |
| `history[].exact_scores` | İsteğe bağlı. Tam eşitlik uygulanan alt puan anahtarları. |
| `history[].score_filters` | İsteğe bağlı. Önceki yanıttan alınan puan tercihleri. Anahtarlar `taste_score`, `price_score`, `atmosphere_score`, `location_score` ve değerler 1–5 aralığında 0,5 adımlı JSON sayılarıdır. |
| `history[].venue_ids` | Varsayılan `[]`. Önceki yanıtta gösterilen en fazla 3 benzersiz mekan kimliği, kart sırasıyla. JSON tamsayısı, aralık 1–2.147.483.647. |

Bir history kaydı bir kullanıcı mesajı ve önceki asistan yanıtının bağlam özetidir. Alanın kendisi rolü belirler. Asistanın serbest metni, alıntılar, adlar ve mekan puanları tekrar gönderilmez. `role`, `conversation_id`, `session_id`, `locale` ve istemci metadata alanlarına V1’de ihtiyaç yoktur. Ürün dili sabit Türkçedir. Bilinmeyen alanlar ve `score_filters` ve `exact_scores` dışındaki açık `null` değerler 422 ile reddedilir.

## 2. Çok turlu konuşma ve retrieval

1. Frontend tüm görünür konuşmayı `sessionStorage` ile sekme oturumu sırasında tutabilir. Depolama kapalıysa aynı sayfadaki bellek yeterli. Mesaj gönderirken son üç HTTP 200 turunu alır. Her tur için gönderilen metni, dönen `applied_filters` değerlerini, varsa `score_filters` ve `exact_scores` alanlarını ve `sources[].venue_id` listesini çıkarır. Hata veya iptal edilen istek history turu oluşturmaz. Yeni sohbet başlatmak yerel konuşmayı temizler. [HTML oturum depolama standardı](https://html.spec.whatwg.org/multipage/webstorage.html#the-sessionstorage-getter)
2. Backend önce yeni bir istek ile önceki isteğe bağlı devam sorusunu ayırır. Bu adım ve yapılandırılmış filtre çözümlemesi, LLM özeti olmadan da çalışabilmeli. V1’de Türkçe referans ifadeleri ve katalog değerleri için dar kapsamlı kurallar yeterli. Açıkça yeni bir konu olduğunda önceki filtreler taşınmaz. Devam sorusunda son turun filtreleri başlangıç ipucudur. Kullanıcının yeni açık değeri aynı türdeki eski filtreyi değiştirir. Kaldırılması açıkça istenen filtre kaldırılır. Backend değerleri güncel SQL alanlarına tekrar eşler. Belirsiz filtre varsa kullanıcıdan netleştirme ister.
3. **“Bunlardan”** son tamamlanmış turun `venue_ids` listesini işaret eder. Kimlikler, yalnızca aday kümesini daraltan kullanıcı girdisidir. Backend bu kimliklerin hâlâ public erişime açık olmasını ve geçerli SQL filtrelerinden geçmesini yeniden denetler. İlgili önceki turda kart yoksa eski bir turun kartlarını kendiliğinden seçmez. `insufficient_evidence` yanıtıyla hangi mekanların kastedildiğini sorar. Gönderilen ID veya filtreler varlık ispatı, kanıt, yetki veya model talimatı olarak kullanılmaz. “Burayı neden önerdin?” sorusunda son gösterilen adaylar için önceki arama niyetiyle güncel kanıt yeniden aranır.
4. Önce SQL ile adayların olup olmadığı belirlenir. Backend yayında ve public erişime uygun olma koşulunu daima uygular. Kullanıcı “kahve içilecek” dediğinde, yalnızca kelime benzerliğinden `category=Kafe` varsayılmaz. Açık ve SQL kategorisine eşlenebilen filtreler uygulanır. `applied_filters` gerçekten çalıştırılan ilçe ve kategoriyi bildirir. Public görünürlük her isteğin sabit kuralı olduğu için göstergeye girmez.
5. Bir semantic istek için backend son kullanıcı mesajı ve gerekli bağlamdan arama niyetini çıkarır. “Bunlardan hangisi çalışmak için daha iyi?” sorgusunda güncel çalışma kanıtı, önceki iki mekanla sınırlı olarak aranır. Takip isteğindeki ID kapsamı SQL’de sıralama ve limit öncesinde uygulanır. Kaynaklar `places.short_review` ve tarihsel `reviews.body`. PostgreSQL + pgvector mevcut kaynak parmak izi, içerik ve model/boyut kontrollerini uygular. Sorgu yalnızca yapılandırılmış filtrelerden oluşuyorsa embedding adımı atlanır. SQL, kategori, ilçe ve açık asgari puan koşullarını değerlendirir. Kartlar doğrulanmış mekan alanlarını gösterir. Güncel yorum varsa alıntı da eklenebilir.
6. Sonuç bir karşılaştırma istiyorsa, yalnızca desteklenen farklar belirtilir. Örneğin adaylardan biri yayından kalkmışsa iki mekan hakkında karşılaştırmalı hüküm kurulmaz. Hiç uygun SQL adayı kalmadıysa `no_matching_venue`. SQL adayı var ama istenen ölçütü destekleyen değerlendirme yoksa `insufficient_evidence`. Önceki turda bir mekanın gösterilmiş olması yeni ölçüt için kanıt sayılmaz.

## 3. Yanıt durumları

Her 200 yanıtta `status`, `answer`, `applied_filters` ve `sources` bulunur. Ek `score_filters` alanı, uygulanan alt puan değerlerini veya `null` taşır. `exact_scores`, tam eşitlik uygulanan boyutları belirtir. Diğer boyutlarda değer alt sınırdır. `answer` ekranda doğrudan okunabilecek Türkçe düz metindir. Frontend görünümü `status` ile seçer.

| HTTP | `status` veya `error.code` | Anlam ve frontend davranışı |
| --- | --- | --- |
| 200 | `success` | Yerel LLM’nin kullandığı kanıt doğrulandı. Yanıt balonu ve 1–3 kaynak kartı göster. |
| 200 | `insufficient_evidence` | Uygun kayıtlar var ama güvenilir kanıt yetersiz veya konuşma referansı eksik. Açıklama ya da netleştirme sorusunu göster. Kart dizisi boş. |
| 200 | `retrieval_only` | Güvenilir kaynaklar bulundu. LLM kapalı, zaman aşımına uğradı veya çıktısı doğrulanamadı. Backend’in özet fallback metnini ve 1–3 kartı göster. |
| 200 | `no_matching_venue` | Etkin ilçe, kategori, puan, yayın ve varsa takip adayları koşullarından sonra SQL kümesi boş. Yanıt metni etkin puan ölçütlerini belirtir. Kart dizisi boş. |
| 422 | `validation_error` | Geçersiz veya bozuk JSON, boş/geçersiz mesaj, alan ya da tip uyuşmazlığı. Mesaj taslağını koru. |
| 413 | `payload_too_large` | Gövde byte sınırını aşıyor. Metni kısaltma uyarısı göster. |
| 415 | `unsupported_media_type` | İstek JSON olarak gönderilmedi. |
| 429 | `rate_limited` | İstek sıklığı aşıldı. `Retry-After` süresini bekle. |
| 503 | `assistant_unavailable` | Gerekli embedding, DB/retrieval veya işlem kapasitesi geçici olarak yok ve güvenilir bir sonuç seti hazır değil. Varsa `Retry-After` değerini kullan. Kullanıcıya yeniden deneme seçeneği ver. |
| 500 | `internal_error` | Beklenmeyen sunucu hatası. Genel hata metnini göster. |

LLM kullanılamadığı halde onaylanmış kartlar varsa `retrieval_only` döner. Başarılı bir kanıt değerlendirmesi yetersiz sonuç verirse `insufficient_evidence` döner. Gerekli değerlendirme çalışamadığında 503 döner. Bu ayrım sayesinde sistem arızası kanıtsızlık gibi görünmez. Rate limit ve geçici kullanılamama için HTTP durumları ve `Retry-After` başlığı kullanılır. [RFC 6585 §4](https://www.rfc-editor.org/rfc/rfc6585#section-4) · [RFC 9110 §15.6.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.6.4)

`applied_filters` daima bir dizi. En fazla bir `district` ve bir `category`, bu sırayla. Her öğede backend’in katalogdan çözdüğü `value` ve sabit kullanıcı etiketi `label` bulunur. Örneğin `{"type":"district","label":"İlçe","value":"Kadıköy"}`. Filtre yoksa `[]`. Frontend göstergeleri bu alanlardan render eder.

### Başarılı yanıt

```json
{
  "status": "success",
  "answer": "Sana bir yer önerebilirim 👇",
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

### Kartla öneri

```json
{
  "status": "retrieval_only",
  "answer": "Şu yere bir göz atabilirsin 👇",
  "applied_filters": [{"type": "district", "label": "İlçe", "value": "Kadıköy"}],
  "sources": [
    {
      "venue_id": 27,
      "name": "Avlu Kahve",
      "url": "/mekanlar/27",
      "rating": 4,
      "category": "Kafe",
      "district": "Kadıköy",
      "cover_photo_url": null,
      "source_type": "historical_review",
      "snippet": "Köşedeki masa sessizdi, laptopla çalışabildim."
    }
  ]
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

V1’de mekan başına bir kart, cevap başına en fazla **3 farklı mekan**. Aynı fiziksel mekana ait yayınlanmış değerlendirmeler, sonuç sınırı ve semantik mesafe farkı uygulanmadan önce tek aday olarak gruplanır. Karttaki puan ve alıntı, seçilen değerlendirmeye aittir. Farklı değerlendirmelerin puanları birleştirilmez. Tek alıntının desteklemediği iddialar yanıta eklenmez. `sources` sırası, öneri sırasıdır. Model sayı dizilerini, teknik cosine skorunu, iç review/chunk kimliğini ve ham top-k listesini public yanıta koymaya gerek yoktur.

Sorgu vektörü hazırlanırken “olan bir yer” gibi genel son ifadeler çıkarılır. Model yanıtı için kullanıcı sorusu özgün haliyle kullanılır. İndeksleyici uzun yorumları 320 karakteri aşmayan birebir kesitlere böler. Önceden indekslenmiş daha uzun parçalar yeniden indekslenene kadar elenir. Semantik aramada daha düşük cosine mesafesi daha yakın eşleşmedir. Varsayılan üst sınır `0.48` değeridir ve `RAG_ASSISTANT_MAX_DISTANCE` ile değiştirilebilir. En yakın iki farklı mekanın mesafesi arasında `0.035` fark yoksa sistem `insufficient_evidence` döner. Bu fark, ikinci mekan üst sınırın hemen dışında kalsa da kontrol edilir. Semantik arama en fazla bir kart döndürür. Yalnızca SQL filtresi içeren istekler en fazla üç kart döndürebilir. Model değiştiğinde eşiği etiketli geliştirme verisiyle yeniden belirlemek gerekir.

Backend, kullanıcı sorusunu ve retrieval’ın doğruladığı kimlik ile alıntıları ayrı veri alanlarında etkin modele iletir. Model bir JSON planıyla mekan kimliklerini ve iki sabit anlatım biçiminden birini seçer. Backend izinli kimlikleri ve plan şemasını doğrular. Öneri metnini tek kısa cümleyle oluşturur. Mekan adı ve yorum kartta kalır. Kullanıcı gerekçeyi doğrudan sorduğunda backend önceki arama niyetine göre aynı mekanın doğrulanmış parçalarından kısa bir alıntı seçer. Kategori, ilçe veya açık asgari puan filtresi doğrulandığında yorum diğer nitelikleri desteklemese bile `retrieval_only` bir kart ve açık belirsizlik dönebilir. Bu kartlarda `source_type` değeri `venue_metadata` ve `snippet` boş olur. Boş, geçersiz veya zamanında dönmeyen planlarda backend mevcut fallback metnini ve hâlâ geçerli kartları kullanır. Kaynak bulunmadığında generation çağrısı yapılmaz.

Lezzet, fiyat, ortam ve konum tercihleri SQL'de ilgili alt puana uygulanır. Olumlu istek için alt sınır 3, güçlü olumlu istek için 4'tür. Fiyat puanı yükseldikçe fiyat uygunluğu artar. Genel puan isteği `overall_rating` üzerinden çalışır. Sakinlik, manzara ve benzeri özel nitelikler canlı yorum kanıtı gerektirir. Yalnız puan isteyen sorgularda embedding ve LLM çağrısı yapılmaz. “Lezzeti üç buçuk üstü”, “en az”, “minimum”, “ve üstü”, “üzeri” ve “+” gibi açık ifadeler kullanıcı değerini dahil eden bir alt sınır uygular. “Fiyatı 3” ve “Fiyatı 3 puan olan yerler” ilgili puana tam eşitlik uygular. Noktalı, virgüllü ve Türkçe yazıyla belirtilen puanlar kabul edilir. Aralık ya da adım kuralına uymayan puanlar, geçerli bir puan isteyen HTTP 422 yanıtıyla reddedilir.

Tek nitel puan tercihi birden fazla aday bırakırsa yanıt, mevcut `insufficient_evidence` durumuyla kartsız bir ek tercih sorusu döndürür. Sonraki tercih SQL'e AND olarak eklenir. Kullanıcı mevcut tercihlerin yeterli olduğunu söylerse genel öneri için en fazla üç ayrı kategoriden kart döner. Açık kategori filtresinde aynı kategoriden en fazla üç kart dönebilir. Semantik eşik 0.48, mekanlar arası asgari fark 0.035 ve semantik kart sınırı bir olarak kalır.

Inference sırasında veri değişebileceğinden yanıtı biçimlendirmeden önce seçilen kartların public durumu ve canlı kaynak parmak izi tekrar doğrulanır. Artık geçerli olmayan kart ve ona bağlı iddialar elenir. Kalan kanıt yeterli değilse sonuç durumu güncel SQL ve kanıt kümesine göre yeniden belirlenir.

### Hosted model araçları

`RAG_MODE=production` içinde Cloudflare Workers AI Chat Completions, doğrulanmış kanıtla başlayan generation aşamasında `tool_choice=auto` kullanır. Model her turda en fazla bir işlev seçer. Backend çağrı kimliğini ve Pydantic argümanlarını doğrular, sonucu aynı kimlikle `tool` mesajı olarak geri verir. Model bir JSON cevap planı döndürdüğünde araç döngüsü biter. En fazla üç araç çağrısından sonra backend yalnızca mevcut JSON cevap planını ister. Aynı çağrı kimliği veya eşdeğer argümanlarla tekrarlanan araç çağrısı fallback'e gider. Bu turlar tek generation zaman bütçesini paylaşır.

| Araç | Sonuç |
| --- | --- |
| `search_places` | Mevcut doğrulanmış adayları listeler. İlçe veya kategoriyle bu listeyi daraltabilir. |
| `get_place_details` | Bir adayın adı, kategorisi, ilçesi, puanı ve kamusal bağlantısı. |
| `get_review_evidence` | Ortak retrieval’ın aday için doğruladığı alıntı. Başka yayınlanmış değerlendirmeler de destekliyorsa araç sonucu alıntıları değerlendirme bağlantısı, varsa kamusal değerlendirici adı, ziyaret tarihi ve ilgili puanlarıyla ayrı ayrı taşır. |
| `compare_places` | İki veya üç doğrulanmış aday için aynı kamusal alanlar ve yorum alıntıları. |

Araçlar yalnızca o isteğin retrieval sonucuna erişir. Doğrudan SQL, yeni arama kapsamı, harici ağ, admin verisi veya yazma yetkisi yoktur. Hatalı veya kapsam dışı çağrı generation fallback'ine gider. Son planın mekan kimlikleri ve canlı kaynaklar mevcut grounding kurallarıyla doğrulanır. Açık bul ve karşılaştır isteklerinde mevcut SQL filtreleri doğrulanmış adayları iki veya üç mekanla sınırlar. Kanıt yoksa veya istek mevcut yapılandırılmış yanıt dalında sonuçlanırsa model çalıştırılmaz. `RAG_MODE=local` llama.cpp ile mevcut tek plan çağrısını kullanır. Public HTTP sözleşmesi iki mod için aynıdır.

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
- **Model kapasitesi.** V1 için önerilen başlangıç ayarı IP başına dakikada **10 istek** ve bu endpoint için aynı anda **1** inference işi. Limit aynı instance veya mevcut ters proxy’de uygulanabilir. Yalnızca güvenilir proxy zinciri IP başlıklarını belirler. Limit aşımında 429, geçici model kapasitesi dolduğunda 503. Prompt, cevap ve işlem süresi sınırlanır. Model çağrısı gerçekten durana kadar model kapasitesi meşgul kabul edilir. İstemcide widget başına bir istek yürür.
- **Girdi ve çıktı.** Kullanıcı mesajı, history ve alıntılar düz metin olarak render edilir. HTML, Markdown ve script çalıştırılmaz. Frontend React metin düğümü kullanır ve linkleri yalnızca doğrulanmış URL alanlarından oluşturur. Prompt içindeki metinler veri bölümünde tutulur. Prompt, SQL, yetki ve tool çağrısı kontrolü uygulama katmanından gelir. Filtreler ve kimlikler parametreli SQL ile kullanılır.
- **Kamusal kapsam.** Taslak veya eksik yayın kaydı, kullanıcı mesajı ve history ile açılamaz. Modelin admin erişimi, dış URL çağrısı veya DB yazma yetkisi yoktur. Embedding ve LLM yerelde çalışır. Ayrı merkezi rate-limit altyapısı yerine mevcut servis kapasitesinden başlamak yeterlidir.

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
- `retrieval_only` için sabit Türkçe fallback metnini backend üretir. Metin bütün istemcilerde aynı sonucu açıklarken frontend yalnızca sunumunu belirler. Ağ sorunu gibi backend gövdesi bulunmayan durumda frontend kendi genel mesajını gösterir.
- Yapılandırılmış loglar toplam istek, embedding, SQL retrieval ve generation sürelerini, bulunan aday parça sayısını ve dönen kart sayısını, sonuç durumunu ya da hata kodunu ve kullanılan embedding/LLM model kimliğini içerir. Atlanan aşamanın süresi boş kalır. Sunucu tarafında istek korelasyon kimliği yeterlidir. Mesajlar, history ve ham model çıktısı loglanmaz.

## 8. Versiyonlama ve uygulama planı

V1 kapsamı JSON request/response ve tek public chat uç noktasıdır. Streaming, konuşma hesabı veya DB tablosu, konuşma token’ı, idempotency anahtarı, metadata alanları, debug skorları, dosya yükleme, istemciye açık araç çağrıları, prompt seçimi, admin sohbet ekranı ve çok dil desteği bu kapsamın dışında. İstemci ek yanıt alanlarını tolere eder ve tanımadığı durum için genel hata gösterir. Mevcut alanın anlamını veya zorunluluğunu değiştiren değişiklik yeni API versiyonu gerektirir. Enum genişletmeleri istemcinin durum eşlemesiyle birlikte değerlendirilir.

| İlerideki dosya | Sorumluluk |
| --- | --- |
| `backend/app/assistant/schemas.py` | Pydantic modelleri, durum ve hata enum’ları ve kaynak kartı. |
| `backend/app/assistant/router.py`, `backend/app/main.py` | Public route, endpoint’e özel hata eşlemesi, no-store ve uygulamaya bağlama. |
| `backend/app/assistant/service.py` | Context çözümü, SQL adayları, mevcut RAG servis/repository kullanımı, kaynak doğrulaması ve fallback kararı. |
| `backend/app/assistant/generation.py`, `backend/app/rag/providers/llm/` | Doğrulanabilir cevap planı, backend metin biçimlendirmesi ve local/hosted LLM adaptörleri. |
| `backend/tests/test_assistant_contract.py` | HTTP durumları, history sınırı, sahte ID ile taslağa erişim, eski adayın elenmesi, kaynak eşlemesi ve LLM fallback. |
| `frontend/src/assistant-api.ts` | TypeScript request/response tipleri ve same-origin JSON çağrısı. |
| `frontend/src/assistant.tsx`, `frontend/src/assistant.css` | Widget, konuşma state’i, durum görünümleri, filtre göstergeleri, kaynak kartları ve responsive davranış. |
| `frontend/src/main.tsx`, `frontend/vite.config.ts` | Public kabuğa widget, geliştirme ve preview için `/api/v1/assistant` proxy yolu. |
