# Türkçe mekan arama değerlendirme taslağı

Venue Review Platform için seçim ölçütü, Türkçe bir sorgunun doğru mekanı ve sorguyu destekleyen değerlendirme metnini ne kadar üst sırada bulduğudur. İlk karşılaştırma Granite 97M, YTÜ ModernBERT-TR-Embed, Harrier 270M ve önceki araştırmada güçlü bir Türkçe referans olan Multilingual E5 Base ile yapılır. Bu taslak 30 sorgu tanımlar. Sonuç etiketleri gerçek mekan verisiyle tamamlanır.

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

## 5. Benchmark çalıştırma protokolü

| Sabit | Çalıştırma kuralı |
| --- | --- |
| Cihaz ve çalışma ortamı | Aynı Ryzen 9 8940HX makine, prize bağlı aynı güç profili ve aynı işletim/çalışma ortamı. CPU zorunlu referans. RTX 5060 karşılaştırması ayrı bir koşu. Aynı testte CPU ve GPU rakamlarını birleştirme. |
| Hassasiyet ve backend | Ortak CPU referansı FP32 ve aynı yerel runtime. GPU çalıştırılırsa bütün adayların ortak desteklediği tek hassasiyet ve aynı CUDA koşulu. INT8, ONNX veya başka optimizasyonlar ayrı koşu. Her model için sürüm, revision, pooling ve normalizasyon kaydedilir. |
| Token bütçesi | İlk karşılaştırmada tokenizer üst sınırı her adayda **128 token**. Special token ve modelin zorunlu talimatı bütçeye dahil. Tokenizer modele özgüdür. Aynı ham parçalar kullanılır. Herhangi bir adayın kırptığı ortak parça varsa önce sınırları herkes için düzelt, sonra korpusu sabitle. Sorgu kırpması varsa raporla. |
| Sorgular ve prompt | Aynı sorgu yazımı, aynı `semantic_query`, aynı SQL koşulları. Granite düz metin, YTÜ `query` prompt’u, Harrier `web_search_query`, E5 Base `query:` ve `passage:` ile çalışır. Her modelin prompt biçimi koşu boyunca sabit kalır. |
| PostgreSQL ve pgvector | Aynı sürüm, ayar, sorgu yolu, public koşulları, adaylar ve parça kimlikleri. İzole test veritabanında aynı snapshot’tan model başına kopya al. Her kopyada aynı parçaların yalnızca o modelle üretilmiş embeddingleri bulunur. Tam cosine sıralaması kullanılır. |
| Batch ve thread | Sorgu batch’i **1**, doküman batch’i **8**, eşzamanlı sorgu **1**. CPU runtime’da başlangıç **8 intra-op**, destekleniyorsa **1 inter-op** thread. Bir aday batch’i karşılayamazsa ortak yeni değerle tüm adayları yeniden ölç. DB ve uygulama süreç sayısını sabit tut. |
| Soğuk ve sıcak koşu | Her adayda **5** bağımsız süreç başlangıcı ve aynı ilk sorgu. Yerel disk önbelleğinin durumu sabit ve raporda belirtilir. Her sıcak oturumdan önce aynı **10** ölçüm dışı embedding ve SQL çalışması. Ardından aynı 30 sorgu, sabit tohumla karıştırılmış sırada **10 tur**. Donanım etkisini azaltmak için adayların çalışma sırasını döndür. |

| Ölçüm | Başlangıç ve bitiş |
| --- | --- |
| Cold model load | Yeni süreçte yerel model/tokenizer yükleme çağrısından kullanıma hazır olana kadar. |
| First query | Yükleme sonrası ilk kullanıcı sorgusunun hazır sonuç süresi. Cold load ayrı raporlanır. |
| Warm embedding p50/p95 | Sorgu metninin tokenizer’a verilmesinden normalize vektörün çağırana dönmesine kadar. GPU koşusunda senkronizasyon ve gerekli aktarım dahil. |
| Search p50/p95 | Hazır vektörle SQL çağrısından sonuç satırları alınıncaya kadar. Filtreleme, kaynak doğrulaması ve mesafe sıralaması dahil. |
| End-to-end p50/p95 | Sorgunun servis girişinden tekilleştirilmiş mekan ve kanıt listesinin hazır olmasına kadar. Her istek için doğrudan ölçülür. |
| Full indexing time, chunks/sec | Model hazır ve ortak parçalar belli iken ilk belge batch’inden son DB commit’ine kadar. Tokenization, embedding, normalizasyon ve yazım dahil. `chunks/sec = başarıyla yazılan parça / toplam süre`. |
| Idle RAM, peak RAM, peak VRAM | Model yüklü ve boşta süreç RSS’si, arama ve indeksleme sırasında ayrı tepe RSS. GPU koşusunda süreç bazlı tepe VRAM. Model yüklemeden önceki değer ve örnekleme aralığı raporlanır. |

## 6. Model seçim matrisi

Ön koşullar, ağırlık dosyaları yerelde hazır olduğunda çevrimdışı çalışabilme, API anahtarı gerektirmeme, projenin dağıtımına uygun lisans ve hedef CPU’da çalışabilirlik. Uygunluk araştırmadan ve çalışma kaydından doğrulanır. Uygun modeller aşağıdaki başlangıç ağırlıklarıyla puanlanır. Kalite tarafına toplam **65 puan** ayrılması, bu ürün için yanlış mekanı veya zayıf kanıtı göstermenin birkaç KiB depolama ya da kısa bir gecikmeden daha önemli olmasına dayanır.

| Ölçüt | Ağırlık | Puanlama | Gerekçe |
| --- | ---: | --- | --- |
| Türkçe retrieval kalitesi | 35 | A/C/D/F için MRR@10 ve nDCG@3 eşit ağırlıkla. | Doğru mekanın ilk sıralarda çıkması ve kısmi kanıtın derecesi temel ürün işlevi. |
| Olumsuzluk ve paraphrase dayanıklılığı | 20 | E grubunda Hit@3 ve B çiftlerinde top-3 consistency eşit ağırlıkla. Sıra kaybı ve ters kanıt sayısı beraber incelenir. | Benzer kelimeler farklı niyet taşıyabilir. Aynı niyet farklı söyleyişle aynı mekanı bulabilmeli. B/E ana kalite puanına bu yüzden ikinci kez girmez. |
| Kanıt yetersizken öneri sunmama | 10 | SQL kümesi dolu G sorgularında `1 − FPR`. | Tam sıralama her zaman aday bulabilir. Desteksiz öneri riski başlı başına ölçülür. |
| Gecikme | 15 | Önceden belirlenen CPU end-to-end p95 bütçesi. Embedding ve SQL ayrımı teşhis için. | Kullanıcı bekleme süresini hisseder. İndeksleme seyrek çalıştığı için ayrı raporlanır. |
| Çalışma belleği | 8 | CPU tepe RAM bütçesi. GPU ayrıca raporlanır, CPU seçiminin parçası olarak iki kez puanlanmaz. | Model, uygulama ve PostgreSQL aynı makinede çalışabilmeli. |
| Model boyutu | 4 | Kullanılan tek ağırlık formatının disk boyutu. | İlk kurulum, dağıtım ve önbellek maliyeti var. Sorgu kalitesine etkisi dolaylı. |
| Vektör ve pgvector maliyeti | 3 | 100.000 parça için ham vektör baytı `100000 × (4d + 8)`. Fixture boyutu ve SQL ölçümü de raporlanır. | Bugünkü korpus küçük. Maliyet büyüme tahmininde anlamlı fakat gecikme sütununu tekrar saymamalı. |
| Uygulama karmaşıklığı | 5 | Yerel yükleme, model prompt/pooling yolu ve seçilen çalışma ortamı için önceden tanımlı 0/50/100 ölçeği. | Bakımı etkiler. Basit model, açık kalite farkına ancak bu dar ağırlık kadar karşılık verir. |

Oranları 0–100 ölçeğine çevir. Düşük değerin iyi olduğu maliyetlerde önceden iki sınır belirle. Hedef veya altı 100, üst maliyet sınırı veya üzeri 0, arası doğrusal. Karmaşıklıkta 100 standart yerel provider yolu, 50 belgeyle desteklenen ek adaptasyon, 0 özel ve bakımı üstlenilmemiş yol. Toplam puan `Σ(ağırlık × ölçüt_puanı / 100)`. Ölçülemeyen bir sütunu 0 varsayma ve ağırlığını diğer sütunlara dağıtma.

Ağırlıkları sonuçları görmeden kaydet. Sonra kalite ve gecikme arasında 5 puan kaydırarak ve bir niyet grubunu sırayla çıkararak sıralamanın değişip değişmediğine bak. Üç paraphrase çifti veya birkaç G sorgusu sonucu belirliyorsa, kazanan ilan etmeden önce farkı doğuran niyetlere gerçek örnek ekle. Sayılar yakınsa doğru alıntıları ve CPU maliyetini sorgu düzeyinde karşılaştır.

## 7. Gerçek mekan verisiyle tamamlama

1. İlk pilot korpusunu izole bir snapshot olarak sabitle ve her sorgunun SQL aday listesini çıkar.
2. İlçe ve kategori değerlerini korpusa göre doğrula. A–F’de yeterince güçlü örneği olmayan niyetleri model çalıştırılmadan önce düzenle. G grubunda hem SQL kümesi dolu ve kanıtı yetersiz sorguları hem varsa boş SQL filtrelerini kapsa.
3. Mekan kimliklerini, 0/1/2 puanları, gerçek alıntıları, nedenleri, kaynak parmak izlerini ve son answerability etiketlerini doldur. Paraphrase çiftlerini ve ters niyetli A04/E03 kontrolünü birlikte gözden geçir.
4. Final 30 sorgu ve eşik ayarı için kullanılacak bağımsız geliştirme örneklerini ayrı sabitle. Her çıktı korpus sürümü, model revision, precision ve çalışma koşuluyla ilişkilendirilsin.
5. Aynı korpusla dört modelin koşusunu yap. Etiketli sorgu başına sonuç, grup metrikleri, kaynak ölçümleri ve karar matrisini birlikte sakla. Üretim seçimi, bu sonuçlar tamamlandığında yapılır.

## Yerel benchmark komutu

`backend` dizininde embedding ortamından çalıştır. Adayların ağırlıkları önceden Hugging Face önbelleğinde bulunmalı. Komut inference sırasında çevrimdışı çalışır. RSS ölçümü için benchmark ortamında `psutil` gerekir.

```powershell
python -m benchmarks.rag_embeddings --device cuda --fixture <snapshot.json> --output <results.json>
```

`POSTGRES_*` değişkenleri Alembic ile hazırlanmış ayrı bir `venue_embedding_benchmark` veritabanını göstermeli. Komut her çalıştırmada geçici bir şema oluşturur ve sonunda kaldırır. CPU referansı için aynı girdilerle `--device cpu` kullan.

Snapshot JSON dosyasında `provenance`, `venues` ve `grades` alanları bulunur. Her mekanın `id`, `name`, `district` ve `category` alanları ile varsa `short_review` metni ve `reviews` metin dizisi verilir. `grades`, 30 sorgu kimliğini ilgili mekan kimliği ve 0–2 puan sözlüklerine eşler. Yazılmamış mekan puanları 0 kabul edilir. Güçlü kanıtı bulunmayan sorgunun sonuçları kanıtsız sorgu olarak raporlanır.

Ölçüm her aday için bir yeni süreç, 10 ısınma sorgusu ve varsayılan 10 tur kullanır. İlk sorgu süresi indeksleme sonrasında ölçülür. Ayrı eşik geliştirme verisi olmadan ham sonuç dönme oranı ve en iyi mesafeler raporlanır. Kalibre FPR bu koşuda boş kalır. Pilot veya sentetik snapshot üretim modeli seçimi için tek başına yeterli kanıt sağlamaz.
