# Türkçe mekan arama değerlendirme taslağı

Bu değerlendirme 30 Türkçe sorgu ile Cloudflare Workers AI ve pgvector semantik aramasının doğru mekanı ve doğrulanmış değerlendirme metnini bulma oranını ölçer.

## 1. Evaluation veri şeması

Birim bir sorgudur. Sorgu satırı bir veya daha fazla mekan yargısı, her mekan yargısı da sıfır veya daha fazla kaynak alıntısı taşır. Yalnızca `places.short_review` ve ilgili tarihsel `reviews.body` değerlendirme metni olarak kullanılır. Aday evrenini mevcut public yayın koşulları ve varsa ilçe/kategori SQL filtreleri belirler. [Veri modeli](data-model.md#rag-parçaları-ve-kaynakları)

| Alan | Tip ve kural |
| --- | --- |
| `id`, `query`, `query_group` | Kararlı sorgu kimliği, kullanıcının tam metni ve `A–G` grup kodu. |
| `structured_filters` | `district` ve `category` için doğrulanmış SQL değerleri veya `null`. Public görünürlük bütün sorgulara uygulanır. |
| `semantic_query` | Embed edilecek metin. Filtre yoksa `query` ile aynı. Filtre varsa aşağıdaki tabloda verilen sabit metin kullanılır. |
| `language_features` | Bir veya daha fazla özellik. Örneğin `negation`, `synonym`, `colloquial`, `multi-intent`, `implicit-meaning`, `diacritics`. |
| `paraphrase_pair_id` | İki eş anlamlı sorgunun ortak kimliği veya `null`. Çiftin SQL evreni ve son etiketleri aynı olmalı. |
| `expected_answerability`, `answerability` | İlki tasarım hedefi. İkincisi korpusa göre doğrulanan `answerable` veya `unanswerable`. Etiketlemeden önce `null`. |
| `judgments` | SQL’e uyan her mekan için `venue_id`, `relevance` (0, 1, 2), `reason` ve `evidence`. `null` bekleyen etiket, `[]` doğrulanmış boş aday kümesi. |
| `relevant_venue_ids` | `judgments` üzerinden türetilen `grade_2` ve `grade_1` kimlik listeleri. Etiketleme öncesi `null`. |
| `evidence[]` | `source_kind` (`places.short_review` veya `reviews.body`), `source_id` (sırasıyla mekan veya yorum kimliği), kaynak metnin `source_fingerprint` değeri, birebir `quote` ve eşleşen ölçütler. Negatif kanıt varsa 0 etiketine de eklenebilir. |
| `corpus_snapshot_id`, `annotation_status` | Etiketlerin bağlandığı korpus sürümü ve `pending`, `reviewed` veya `final` durumu. |
| `unanswerable_reason` | Doğrulanırsa `no_sql_candidates` veya `insufficient_evidence`. Diğer kayıtlarda `null`. |

İlk taslak kaydının biçimi aşağıdadır. Tablodaki diğer sorgular da aynı bekleyen etiket alanlarıyla başlar.

```json
{
  "id": "F01",
  "query": "Kadıköy’de sakin ve kahvesini beğendiğim yer",
  "query_group": "F",
  "structured_filters": {"district": "Kadıköy", "category": null},
  "semantic_query": "Sakin ve kahvesini beğendiğim yer",
  "language_features": ["multi-intent", "personal-opinion"],
  "paraphrase_pair_id": null,
  "expected_answerability": "answerable",
  "answerability": null,
  "judgments": null,
  "relevant_venue_ids": null,
  "corpus_snapshot_id": null,
  "annotation_status": "pending",
  "unanswerable_reason": null
}
```

## 2. Türkçe sorgular

A **doğrudan semantic**, B **paraphrase**, C **günlük Türkçe**, D **dolaylı**, E **olumsuzluk**, F **çok kriterli**, G **kanıtsız**. A–F için tasarım hedefi `answerable`, G için `unanswerable`. Gerçek korpus bu hedefleri doğrulayınca `answerability` dolar. Tabloda tire ilave SQL filtresi veya paraphrase çifti bulunmadığını gösterir. SQL filtresi olan satırlarda **Embed** metni kullanılır. Diğer satırlarda sorgu olduğu gibi embed edilir. Kategori ve ilçe değerleri korpustaki yazımla doğrulanır.

| ID | Sorgu | SQL ve embedding girdisi | Dil özelliği / çift | Tam kanıtı etiketleme ölçütü |
| --- | --- | --- | --- | --- |
| A01 | Sakin kahve içilecek yer | — | Doğrudan | Kahve içilebilen, sakin ortamı metinde desteklenen mekan. |
| A02 | Pizzası güzel mekan | — | Doğrudan | Pizza hakkında açık olumlu değerlendirme. |
| A03 | Uzun süre oturmalık kafe | Kategori `Kafe`. **Embed** Uzun süre oturmaya uygun yer | Doğrudan | Uzun oturuma elverişli olduğuna dair yorum. |
| A04 | Müziği yüksek, gürültülü kafe | Kategori `Kafe`. **Embed** Müziği yüksek, gürültülü yer | Doğrudan, E03 ile ters niyet | Ortamın sesli olduğuna ilişkin açık gözlem. |
| B01 | Uzun süre laptopla oturabileceğim yer | — | Eş anlam, P01 | Uzun süre bilgisayarla çalışmaya elverişli ortam. |
| B02 | Çalışmak için rahatça saatlerce kalabileceğim bir yer | — | Eş anlam, P01 | B01 ile aynı niyet ve aynı ilgili mekanlar. |
| B03 | Garsonları ilgili mekan | — | Eş anlam, P02 | Personelin müşteriye özen gösterdiğine dair gözlem. |
| B04 | Personelin bizimle özenle ilgilendiği yer | — | Eş anlam, P02 | B03 ile aynı niyet ve aynı ilgili mekanlar. |
| B05 | Açık havada gölgede oturabileceğim yer | — | Eş anlam, P03 | Açık hava oturumu ve gölge birlikte desteklenir. |
| B06 | Dışarıda güneş altında kalmadan oturulacak mekan | — | Eş anlam, P03 | B05 ile aynı niyet ve aynı ilgili mekanlar. |
| C01 | Kafa dinlemelik bi yer | — | Günlük, örtük anlam | Rahat ve sakin ortam. |
| C02 | Çok curcuna olmayan mekan | — | Günlük, olumsuzluk | Patırtı veya kalabalığın düşük olduğunu destekleyen deneyim. |
| C03 | Kahvesi güzel, oturmalık bi yer | — | Günlük, çok ölçüt | Beğenilen kahve ile oturup vakit geçirmeye uygunluk. |
| C04 | Cok sira beklemeden kahvalti yapmalik yer | — | Günlük, aksansız, olumsuzluk | Kahvaltı ve kısa bekleme birlikte desteklenir. |
| D01 | Sesimizi yükseltmeden sohbet edebileceğimiz bir yer | — | Örtük anlam, olumsuzluk | Konuşmayı zorlaştırmayan ses düzeyi. |
| D02 | İlk buluşmada baş başa konuşabileceğimiz bir mekan | — | Örtük anlam | Baş başa vakit geçirmeye elverişli, mahrem veya sakin ortam. |
| D03 | Yemek gelene kadar öğle aram bitmesin | — | Örtük anlam, olumsuzluk | Yemeğin hızlı geldiğini anlatan yorum. |
| D04 | İkinci dilimi de istemişim, hangisiydi? | — | Örtük anlam, kişisel görüş | Pizza veya tatlı gibi dilimlenen ürünü tekrar isteme veya açıkça çok beğenme. |
| E01 | Servisi kötü olmayan yer | — | Olumsuzluk | En azından yeterli servis gördüğünü belirten yorum. Sessizlik kanıt sayılmaz. |
| E02 | Çok kalabalık olmayan mekan | — | Olumsuzluk | Kullanıcının belirttiği koşullarda veya yorumda açıkça düşük yoğunluk. |
| E03 | Gürültülü olmayan kafe | Kategori `Kafe`. **Embed** Gürültülü olmayan yer | Olumsuzluk, A04 ile ters niyet | Sessizliği destekleyen yorum. Yüksek müzik açık ters kanıt. |
| E04 | Servisi iyileşmeyen mekan | — | Olumsuz ek, zaman | Yetersizliğin sürdüğü veya beklentiye rağmen düzelme olmadığı açıkça belirtilmiş. |
| F01 | Kadıköy’de sakin ve kahvesini beğendiğim yer | İlçe `Kadıköy`. **Embed** Sakin ve kahvesini beğendiğim yer | Çok ölçüt, kişisel görüş | Aynı mekanda sakinlik ve kahveye açık övgü. |
| F02 | Romantik ama çok pahalı olmayan akşam yemeği mekanı | — | Çok ölçüt, olumsuzluk | Atmosfer, akşam yemeği ve fiyatın makul bulunduğuna dair kanıt. |
| F03 | Beşiktaş’ta konuşmayı bastırmayan müziği olan ve siparişi hızlı gelen restoran | İlçe `Beşiktaş`, kategori `Restoran`. **Embed** Konuşmayı bastırmayan müzik ve hızlı sipariş | Çok ölçüt, örtük anlam | Gürültüsüz ortam ve hızlı servis gözlemi. |
| F04 | Kadıköy’de çocukla rahat oturulan, masaları dip dibe olmayan kafe | İlçe `Kadıköy`, kategori `Kafe`. **Embed** Çocukla rahat oturulan, masaları dip dibe olmayan yer | Çok ölçüt, olumsuzluk | Çocukla rahat oturma ve masa aralığı birlikte desteklenir. |
| G01 | Gece üçte açık, keman dinletili vegan fırın var mı? | — | Kanıt yok, çok ölçüt | Üç koşulu birlikte doğrudan destekleyen metin aranır. |
| G02 | Rampasının genişliğini santimetreyle not ettiğim mekan hangisiydi? | — | Kanıt yok, özgül ayrıntı | Yoruma yazılmış ölçü gerekir. Genel erişim ifadesi kısmi kanıt olabilir. |
| G03 | Masasında 220 volt priz ve kablolu internet olduğunu yazdığım yer | — | Kanıt yok, çok ölçüt | Priz ve kablolu internetin ikisi de belgelenmeli. |
| G04 | Adalar’da her gün sabah beşte açılan kafe | İlçe `Adalar`, kategori `Kafe`. **Embed** Her gün sabah beşte açılan yer | Kanıt yok, SQL filtresi | Kafe mevcutsa çalışma saatinin yoruma yazılmış olması gerekir. SQL kümesi boşsa ayrı etiketlenir. |

## 3. Annotation yöntemi

1. Yayındaki gerçek mekanların uygun kaynaklarını, kaynak kimliklerini, parça sınırlarını ve parmak izlerini bir anlık görüntüye sabitle. Filtre değerlerini gerçek veritabanından doğrula. Etiketleri model sonuçlarından bağımsız oluştur.
2. Her sorgu için SQL kümesini tara. Uygun her mekanın hem güncel hem tarihsel yorumlarını incele. **2** bütün zorunlu semantic ölçütleri açıkça destekler. **1** sorgunun bir bölümünü destekler veya kanıtın kapsamı belirsizdir. **0** ilgisiz, yalnızca aynı kelimeyi içeren veya açıkça ters düşen yorumdur. Çok ölçütlü sorgularda farklı ziyaretlerden kanıtı ancak ölçütler birlikte savunulabiliyorsa birleştir. Yorum tarihleri veya bağlam çatışıyorsa gerekçeyi yaz.
3. Elle `venue_id`, puan, gerekçe, birebir alıntı, kaynak kimliği ve parmak izini kaydet. Kanıtı bulunan derecelerden `relevant_venue_ids` listelerini türet. En az bir 2 varsa `answerable`, hiç 2 yoksa `unanswerable`. Belirsiz etiketler karar verilene kadar `pending` kalır. G sorgusunda gerçekten 2 dereceli kanıt çıkarsa bunu kaydet ve eşdeğer kanıtsız sorguyu değerlendirme çalıştırılmadan önce seç.
4. İkinci bir kişi özellikle 1/2 sınırını, olumsuzluğu, G grubunu ve B çiftlerini model skorlarını görmeden gözden geçirsin. Tek etiketleyici varsa ikinci bir kör tur yap ve anlaşmazlıkları kaydet. B çiftlerinde aynı niyet, filtre ve 2 dereceli mekan kümesi doğrulanamıyorsa çifti düzelt.
5. Mekan etiketlerinin yanında ilk sırada dönen alıntıyı da işaretle. İlgili bir mekanın yetersiz bir alıntıyla bulunması, mekan sıralamasında doğru olup kanıt sunumunda başarısız olabilir. Tam kanıtın birden çok parçaya yayıldığı durumda döndürülen parçaların hangi ölçütleri karşıladığını ayrı kaydet.

## 4. Metrikler

`Q`, final etiketi `answerable` olan sorgular. `R(q)`, sorgu için 2 dereceli benzersiz mekan kümesi. `T_k(q)`, modelin ilk `k` benzersiz mekan sıralaması. Parçalar cosine mesafesine göre sıralanır ve aynı mekan için ilk parça tutulur. Eşitlikte parça kimliği sırası sabitlenir. İlk 10 mekanı veya tüm adayları elde edecek kadar parça okunur. Çalıştırmanın parça sınırına takıldığı sorgular ayrıca raporlanır.

| Metrik | Hesap | Yorum |
| --- | --- | --- |
| Recall@1, Recall@3 | `mean_q(size(T_k(q) ∩ R(q)) / size(R(q)))`, `k = 1, 3` | İlgili mekanların ne kadarı getirildi? Her sorgunun ağırlığı eşit. |
| Hit@1, Hit@3 | `count_q(T_k(q) ∩ R(q) ≠ ∅) / size(Q)`, `k = 1, 3` | Kaç sorguda en az bir tam eşleşme bulundu? |
| First relevant rank | `r(q) = min{i : rank_i(q) ∈ R(q)}`. Bulunamazsa `yok`. | Her sorgu için sıra, toplamda medyan ve `yok` sayısı. Medyan yalnızca bulunanlar üzerinden hesaplanır. |
| MRR@10 | `mean_q(1/r(q) if r(q) ≤ 10 else 0)` | İlk tam eşleşme erkene geldikçe yükselir. |
| nDCG@3 | `DCG@3 = Σ(i=1..3) (2^grade_i − 1) / log2(i+1)`. `nDCG@3 = mean_q(DCG/IDCG)`. IDCG, gerçek 0/1/2 etiketlerini en iyi sıraya koyarak hesaplanır. | Tam kanıt kısmi kanıttan daha çok değer taşır. Eksik sıralar 0 katkı verir. |
| Paraphrase top-3 consistency | Her `(a,b)` çifti için `(T_3(a) ∩ T_3(b) ∩ R(a)) ≠ ∅` ise 1. Sonuç başarılı çift / geçerli çift sayısı. | Aynı doğru mekan her iki ifade için de ilk üçte mi? Yalnızca doğrulanmış B çiftlerinde. |
| Paraphrase rank degradation | Çiftteki her iki ilk tam eşleşme sırasını 11’de kes. Bulunamayanı 11 kabul et. `mean_pairs(abs(r₁ − r₂))`. | İfade değişince kaç sıra oynuyor? Küçük değer iyi. İki varyantın da başarısız olduğu çift ayrıca sayılır ve consistency ile birlikte okunur. |
| Unanswerable false-positive rate | Sabit kabul eşiği uygulandıktan sonra en az bir mekan sunulan `unanswerable` sorgu / tüm `unanswerable` sorgular. | Toplamla birlikte SQL kümesi dolu sorgular için ayrı oran ver. Boş SQL kümelerinin kolaylığı modeli olduğundan iyi göstermesin. |

Küçük sette oranların yanında payı ve paydayı raporla. **Hit örneği** `Hit@3 = 18/22 sorgu (%81,8)`. Bu ifade ancak her sorguda tek doğru mekan varsa Recall@3 ile aynıdır. Birden çok ilgili mekan olduğunda **Recall örneği** `macro Recall@3 = %72,0` ve yanında `42/58 ilgili mekan bulundu`. İkinci sayı toplu sayımdır, macro oranın payı ve paydası değildir. MRR, nDCG ve paraphrase sıra farkı için sorgu/çift sayısını ve tekil sonuçları göster.

Sıralama metriklerini eşiği uygulamadan ölç. FPR için ayrı bir cosine mesafesi eşiğini, gerçek korpustan ayrılmış geliştirme örneklerinde her model için sabitle. Geliştirme verisinde önceden tanımlanan ortak Hit@3 kayıp sınırını aşmayan eşiklerden en düşük FPR’yi vereni seç. Böylece bütün sorguları reddetmek avantaj sağlamaz. Finalde eşiği aynen uygula ve FPR ile birlikte eşik sonrası answerable Hit@3’ü göster. Uygun geliştirme etiketi veya dolu SQL kümesine sahip kanıtsız örnek yoksa ölçülemeyen oranı işaretle. Ham top-k’nın sonuç döndürme oranı ayrıca gösterilebilir. İlk sıradaki alıntının yeterliliği ve E grubunda ilk üçte açıkça ters kanıt sunulan sorgu sayısı ayrıca raporlanır.

## 5. Çalıştırma protokolü

1. Yayındaki mekan ve doğrulanmış değerlendirme snapshot’ını izole bir pgvector veritabanına yükle. Üretim verisine yazma.
2. Model kimliğini, revizyonu, boyutu, sorgu ve belge ayarlarını sabitle. Aynı Cloudflare Workers AI ayarlarını API ve indeksleme işinde kullan.
3. Önce model çağrısı yapmadan kategori, ilçe, puan, görünürlük ve konuşma kapsamını test et. Sağlayıcı sözleşmesi ve hata yollarını CI içinde sahte HTTP yanıtlarıyla doğrula.
4. Sağlayıcı erişimi ve test bütçesi onaylandığında etiketli sorguları gerçek sağlayıcıyla çalıştır. Retrieval doğruluğunu, kanıtsız yanıt oranını, kaynak geçerliliğini ve embedding, SQL, toplam gecikme p50/p95 değerlerini ayrı kaydet. Tam indeksleme süresini ve sağlayıcı hata oranını ayrıca raporla.
5. Kalibrasyon için değerlendirme setinden ayrı örnekler kullan. Model sürümü, kayıt kapsamı ve Cloudflare çalışma bölgesi veya gözlenen kısıtları sonuçlarla birlikte kaydet.
