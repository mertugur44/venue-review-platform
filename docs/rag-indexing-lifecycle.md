# Embedding indeksleme yaşam döngüsü taslağı

Venue Review Platform için öneri, içerik değişikliğiyle birlikte PostgreSQL’e dayanıklı iş kaydı yazmak ve embedding’i commit sonrasında tek bir yerel süreçte üretmek. İlk backfill ve elle onarım aynı sürecin tek seferlik CLI çalıştırmasıyla yapılır. Otomatik indeksleme açıldığında Docker Compose aynı komutu uzun ömürlü tek bir servis olarak çalıştırır. 15–30 mekan için sürekli çalışan bir worker hacim nedeniyle gerekli değildir. Otomatik indeksleme isteniyorsa worker’ın değeri, admin isteğini uzatmadan işleri tamamlaması ve yeniden başlatma sonrasında devam etmesidir.

Çalışan sürümde `python -m app.rag.index_cli --watch 30`, yayınlanan ve güncellenen kaynakları commit sonrasında tarar. Kaynak ve kayıtlı parmak izi yeniden başlatmalarda da değişikliğin tespitini sağlar. Parçalar 320 karakterlik kaynak kartı sınırına ve modelin token sınırına uyar. Aşağıdaki iş tablosu akışı gelecekteki kuyruk taslağıdır.

Render'da üretim API'si açılırken aynı uzlaştırma işlemi çalışır. API, mevcut hosted embedding ayarlarıyla en fazla 30 saniye bekleyerek yeni bir tarama başlatır. Admin kayıtları embedding sonucunu beklemez. Düzenlenen eski metin, parmak izi kontrolü nedeniyle yeni vektör gelene kadar semantik aramadan çıkar. Silme, bağlı parçaları PostgreSQL foreign key zinciriyle kaldırır. Uygulama yeniden açıldığında eksikler ilk taramada ele alınır. Ayrı Compose indeksleyicisi kullanıldığında API içindeki tarama `RAG_INDEX_WATCH=0` ile kapatılır.

## 1. Veri ve süreç sorumlulukları

- **Yazma yolu** mevcut admin kaydetme işlemi içinde yayın uygunluğunu ve kaynak değişikliğini değerlendirir. Gerekirse deterministik parçaları ve `pending` işlerini aynı DB transaction’ında yazar. Modeli yüklemez.
- **İndeksleyici** Cloudflare Workers AI sağlayıcısıyla vektör üretir ve sonuçları kısa transaction’larda kaydeder. Docker’da API ve worker aynı backend kodunu, PostgreSQL’i ve model kimliği ayarını kullanır. Worker, migration başarıyla tamamlandıktan sonra başlar.
- **Repository** güncel kaynağın parmak izini, alıntının o kaynağa ait olmasını, public yayın koşullarını ve model/boyut uyumunu aramada doğrulamaya devam eder. İndeksin hazır olmadığı kaynaklar mekan listesi ve detay sayfasında yayın koşullarına göre görünür. Semantik aramada yalnızca güncel kanıt bulunur. [RAG veri modeli](data-model.md#rag-parçaları-ve-kaynakları)

**Parça kimliği** kaynak türü, kaynak kimliği ve pozisyondur. Kısa yorumu bütçeye uyduğunda tek parça olarak sakla. Uzun kaynakları sabit kuralla, kaynak metinden birebir kesitler halinde böl. Parça üretimi DB yazma yolunda ucuz ve deterministik çalışmalı. Model tokenizer’ı ve inference worker tarafında çalışır. Seçilen modelin girdi bütçesini aşan parça sessizce kırpılırsa alıntı ile embedding’in kapsamı ayrışabilir. Bu yüzden sınırı worker’da doğrula ve gerekiyorsa parçalama kuralını düzeltip yeniden indeksle.

**Kaynak parmak izi** tam kaynak metnin UTF-8 baytlarının SHA-256 özetidir. Boşluk kontrolü yalnızca bir kaynağın indekslenecek içerik taşıyıp taşımadığını belirler. Hash, saklanan metinden hesaplanır. `review_chunks.source_fingerprint` başarılı embedding’in kaynak sürümünü temsil eder. Yeni parçanın embedding’i hazır olana kadar bu alan, vektör ve `embedding_model` boş kalır. Job kendi hedef parmak izini ayrı taşır.

## 2. İçerik ve yayın akışları

| Olay | İçerik transaction’ında | Commit sonrasında |
| --- | --- | --- |
| Published mekan oluşturma | Yayın için gerekli alanlar doğrulanır. Boş olmayan `short_review` varsa mekan kimliği alındıktan sonra parçalar ve `pending` işler yazılır. | Worker embedding üretir. Admin yanıtı DB commit’ine kadar bekler. |
| Draft mekan oluşturma | Mekan kaydedilir. Taslak kaynak için parça veya iş açılmaz. | İndeksleme yayın anında planlanır. |
| Draft → published | Yayına uygun mekanın kısa yorumu ve tarihsel yorumları kontrol edilir. Aktif model, boyut, parmak izi ve parça planı uyan hazır parçalar yeniden kullanılır. Eksik veya eski parçalar için iş açılır. Aynı hedef için terminal hata varsa açık retry beklenir. | Hazır parçalar hemen aranabilir. Eksikler işlendikçe aramaya girer. |
| `short_review` düzenleme | Tam metin değiştiyse eski parça seti ve bağlı işler aynı transaction’da silinir. Yeni metin dolu ve mekan public erişime uygunsa yeni parçalar ve işler aynı transaction’da yazılır. | Yeni embedding hazır olana kadar kaynak semantik aramada görünmez. Taze tarihsel yorumlar kendi kaynakları üzerinden aranabilir. |
| Metin dışı mekan düzenleme | Fotoğraf, puan, adres, ilçe veya kategori değişikliğinde kaynak metni ve public uygunluğu aynıysa embedding yeniden üretilmez. Public uygunluk değişirse yayın geçişi kuralları uygulanır. | SQL filtreleri güncel mekan alanlarını kullanır. |
| Published → draft | `pending` ve `processing` işlerini ilgili job satırlarını silerek iptal et. Güncel hazır parçaları, tamamlanmış işleri ve terminal hata kayıtlarını sakla. | Public filtresi taslağı aramadan çıkarır. Tekrar yayınlanan, değişmemiş ve aynı modelle kodlanmış kaynaklar yeniden kullanılır. |
| Mekan silme | PostgreSQL, mekanın doğrudan parçalarını ve `visits → reviews → review_chunks` zincirini siler. Parçanın vektörü satırla birlikte gider. `review_chunks → embedding_jobs` FK’sı işleri siler. | Silme sırasında çalışan inference sonucu atılır. Ayrı temizlik servisine gerek kalmaz. |
| Tarihsel yorum ekleme veya düzenleme | İleride `reviews.body` yazan akış, kısa yorumla aynı planlayıcıyı kullanır. Public mekanda yeni/değişen gövde için parçaları ve işleri yaz. Draft mekanda yeni iş açma. Silinen yorumun parçaları ve işleri FK zinciriyle gider. | Tarihsel kaynak kendi parmak iziyle doğrulanır. Mevcut admin düzenleyicisi kısa yorumu güncellediğinde kendiliğinden tarihsel yorum oluşturulmaz. |

Değişen metnin önceki vektörü yeni metnin aranmasına yardımcı olmaz. Bu ölçekte onu aynı işlemde kaldırmak, tek pozisyon için iki sürüm tutmayı ve başarısız iş sonrası eski içeriği yayına verme olasılığını ortadan kaldırır. Aynı metin, aynı model ve aynı parça planı için yapılan zorunlu yeniden üretimde ise hazır ve doğrulanmış vektör, yeni vektör başarıyla yazılana kadar kullanılabilir.

## 3. Job durumları ve hatalar

Mevcut `embedding_jobs` her `review_chunk_id` için en fazla bir satır tutuyor. Dört mevcut durum V1 için yeterli. İleride eklenecek dar kapsamlı şema değişikliği işin `target_model_id`, `target_source_fingerprint`, `next_attempt_at` ve `finished_at` değerlerini saklar. Boyut model kimliğinin sözleşmesinden okunur ve yazımda tekrar doğrulanır. Eski, hedefi doğrulanamayan işlerden embedding üretilmez. Backfill bunları canlı kaynaktan planlanan işler ile değiştirir.

| Durum | Geçiş ve anlamı |
| --- | --- |
| `pending` | Oluşturulmuş veya retry zamanını bekleyen iş. Süresi geldiğinde tek tüketici işi alır, `attempt_count` artırır ve `processing` olarak commit eder. |
| `processing` | DB işleminden ayrı olarak inference çalışıyor. Başarılı sonuç, embedding ve `completed` durumuyla aynı transaction’da yazılır. |
| `completed` | İş, hedef kaynak ve model için bitti. `finished_at` son başarılı indeksleme zamanıdır. Yeniden kullanım için canlı parmak izi ve model ayrıca kontrol edilir. |
| `failed` | Kalıcı hata veya deneme bütçesi dolmuş. İş otomatik olarak yeniden alınmaz. Kod veya yapılandırma düzeltildikten sonra operatör açıkça yeniden planlar. |

Geçici iş hataları için **ilk deneme dahil en fazla üç deneme** ile başla. Örnek aralıklar 30 saniye ve 2 dakika. Bu aralıklar aynı hatayı hemen tekrarlamadan yerel bir arızanın düzelmesine zaman tanır. Geçersiz embedding veya girdi bütçesini aşan parça bir sonraki denemede kendi kendine düzelmeyeceği için ilgili iş doğrudan `failed` olur. Model dosyası eksikse veya model kimliği/boyut yapılandırması uyumsuzsa worker başlangıçta hata verir ve kuyruktaki işleri tüketmeden çıkar. Worker yeniden başladığında yarım kalan `processing` işlerini, deneme bütçesi varsa `pending`, yoksa `failed` olarak kurtarır.

Admin kaydı inference hatası yüzünden geri alınmaz. Kaynak değişikliği ve iş kaydı aynı commit’in parçasıdır. İş kaydı için DB yazımı başarısız olursa içerik transaction’ı da geri alınır. Inference daha sonra başarısız olursa içerik kalır, hazır olmayan kaynak semantik sonuç üretmez ve hata operatöre görünür olur.

## 4. Transaction sınırları ve yarış koşulları

1. **İçerik ve iş oluşturma.** Admin kaynağı ve yayın durumunu değiştirir, eski parça setini gerektiğinde kaldırır, yeni parçaları ve işleri yazar ve commit eder. Review yazan akış da bağlı mekan satırını önce kilitler.
2. **İş alma.** Worker kısa bir DB transaction’ında uygun job satırını kilitleyip `processing` yapar. Job ID, chunk ID, deneme numarası, model kimliği ve hedef parmak izini kaydeder. Parça ve kaynak anlık görüntüsünü okur. Kaynak silinmiş veya hedef parmak izi değişmişse inference’a başlamaz. İş alma transaction’ı kaynak satır kilidi almaz ve inference öncesinde biter.
3. **Inference.** Worker metni yerel bellekte işler. Bu sırada DB transaction’ı veya satır kilidi açık kalmaz.
4. **Sonucu yazma.** Yeni bir transaction’da kilit sırası **mekan → varsa review → chunk → job**. Kilitleri aldıktan sonra canlı kaynaktan hash hesaplanır. Mekanın public uygunluğu, kaynak ve chunk kimliği, chunk içeriği, job ID/deneme numarası, `processing` durumu ve hedef model doğrulanır. Hepsi uyuşursa normalize vektör, model kimliği ve parmak izi `store_chunk_embedding` ile yazılır. Aynı commit’te iş `completed` olur. İş veya kaynak artık geçerli değilse sonuç atılır. Doğrudan SQL güncellemesi yüzünden eski hedefin job satırı kalmışsa yalnızca aynı ID ve deneme numarası hâlâ geçerliyken o iş iptal edilir. Ön kontrolde geçersiz bulunan işleri kapatmak ve hata kaydetmek için de aynı kilit sırası ve kimlik doğrulaması kullanılır.

**A → B örneği.** A’nın işi eski chunk ve job kimlikleriyle başlar. Admin B’yi kaydederken A’nın chunk’ı ve job’ı silinir. B’nin yeni chunk’ı ve job’ı aynı commit’te oluşturulur. A geç bittiğinde eski iş kimliği ve canlı parmak izi doğrulamasını geçemez. A sonucu önce yazıldıysa B’nin commit’i o parçayı kaldırır. Metin A → B → A biçiminde eski haline dönse bile iş kimliği değiştiği için ilk A işi yeni A işini tamamlayamaz. Bir arama SQL sorgusunun anlık görüntüsü B commit’inden sonra başladıysa A’yı döndüremez. Commit öncesi başlamış bir sorgu PostgreSQL’in o andaki görünümünü kullanır. [PostgreSQL Read Committed](https://www.postgresql.org/docs/17/transaction-iso.html#XACT-READ-COMMITTED)

**Tek tüketici ve restart.** Sürekli worker ve tek seferlik CLI tüketicisi aynı PostgreSQL oturum kilidini almaya çalışır. Kilidi alamayan ikinci tüketici iş almaz. Kilit açıkken DB bağlantısı süreç için ayrılır, ancak işlem yalnızca kısa DB adımlarında açılır. Worker başlarken kilidi aldıktan sonra eski `processing` işleri kurtarır. Bağlantı koparsa o worker sonucu yeni bağlantıyla yazmaya çalışmadan çıkar. Normal kapanışta kilit bırakılır. Bu tasarım işlem sırasında satır lease’i veya heartbeat gerektirmeden restart kurtarmasını sağlar. [PostgreSQL advisory locks](https://www.postgresql.org/docs/17/explicit-locking.html#ADVISORY-LOCKS)

## 5. Model değişimi ve yeniden indeksleme

### Model geçişi

Mevcut şema bir kaynak ve pozisyon için bir chunk, chunk başına da tek vektör taşıyor. `embedding_model` aramada embedding uzaylarını ayırıyor, fakat aynı parçanın iki model vektörünü yan yana tutmaya izin vermiyor. Model kimliği ağırlık ve revizyonla birlikte çıktı boyutu, pooling, normalizasyon ve query/document ayarlarını temsil etmeli. Değişen embedding ayarı yeni kimlik alır. Model adı kullanıcıya gösterilen kısa etiket olarak kalabilir.

Cloudflare Workers AI embedding modeli veya revizyonu değiştiğinde kısa bir **semantik arama bakım penceresi** kullan. Normal mekan listeleme/detay işlemleri bu pencereye bağlı değildir.

1. Yeni modeli değerlendirmede ve izole test verisinde doğrula. Bakım sırasında admin yazımlarını kısa süreliğine durdur ve eski worker’ı kapat. Böylece kaynaklar ve planlanan iş kümesi geçiş boyunca sabit kalır.
2. CLI ile yeni hedef model için tüm public kaynakları planla ve işleri tüket. Yeni vektör hazır olduğunda ilgili satıra atomik yazılır. Henüz işlenmemiş eski vektörleri topluca silmeye gerek yoktur. Vektörü değişen satırda eski model vektörü yerini yenisine bırakır.
3. Kapsamı doğrula. İndekslenebilir her kaynak için doğru parça seti, canlı parmak izi, hedef model/boyut ve terminal hata sayısı kontrol edilir. Başarılı olursa sorgu sağlayıcısı ve worker aynı yeni model kimliğiyle açılır.
4. Geçiş başarısızsa eski modelle mevcut kaynaklar yeniden indekslenir ve kapsam doğrulandıktan sonra semantic arama açılır. Aynı tablodaki üzerine yazılmış vektörler için geri dönüşün maliyeti yeniden üretimdir.

Kesintisiz geçiş bir gereksinim olursa chunk kimliği ile model kimliğini ayrı bir embedding tablosunda birleştir. O zaman eski model arama hizmetinde kalırken yeni model paralel hazırlanabilir ve doğrulama sonrası aktif model tek adımda değişebilir. Küçük korpus ve tek admin için bu ek şema ve geçiş süreci V1 kapsamının dışında kalır.

### Re-index CLI kapsamı

Aşağıdaki seçenekler uygulama taslağıdır.

| Kapsam | Önerilen davranış |
| --- | --- |
| `--all` | Public korpusu ve tarihsel yorumları tara. Bootstrap için eksikleri planla. `--force` verilirse hâlihazırda sağlıklı parçaları da yeniden üret. |
| `--place <id>` | Yalnızca mekanın kısa yorumunu ve tarihsel yorumlarını tara. |
| `--stale-only` | Parçası veya geçerli vektörü eksik olan, parmak izi/provenance doğrulanamayan, model/boyutu uyumsuz veya parça planı değişmiş kaynakları planla. `--all` veya `--place` ile birleşir. |
| `--model <id>` | Hedef embedding uzayını seç. Olağan koşuda ID aktif modele eşit olmalı. Farklı bir hedef, açık bakım geçişinde kullanılır. |
| `--dry-run`, `--retry-failed` | İlki etkilenen kaynak, parça ve iş sayısını gösterir. İkincisi düzeltme sonrası terminal işlere açıkça yeni deneme bütçesi verir. Yeni iş ID’si oluşturulur. |

Planlama idempotent olmalı. Aynı hedef ve parmak izi için hazır bir vektörü veya bekleyen işi gereksiz yere değiştirme. Geçerli bir `pending` veya `processing` işine ikinci iş ekleme. Doğrudan SQL ile yapılan import/düzeltmelerde re-index taraması eksikleri planlar. Admin tarafında ilk sürümde komut çalıştırma ve sonuç özeti yeterlidir.

## 6. Minimum gözlemlenebilirlik ve V1 kapsamı

- **Worker başlangıcı:** model kimliği ve boyut, model yükleme süresi, kurtarılan iş sayısı.
- **İş sonucu:** job/chunk kimliği, durum, deneme numarası, hata kodu, inference ve toplam iş süresi. Tam yorum metni loglanmaz.
- **Operatör özeti:** aktif modele göre hazır/eksik/stale parça sayıları, bekleyen/işlenen/başarısız işler, son başarılı indeksleme zamanı ve en eski bekleyen işin yaşı. CLI bu sayıları doğrudan PostgreSQL’den okuyabilir. Model geçişinde aynı özet kaynak kapsamını doğrular.

V1 kapsamı tek model, tek tüketici, PostgreSQL iş tablosu, basit CLI ve yapılandırılmış süreç loglarıdır. Redis, Celery, RabbitMQ, request-process background task’leri, çok worker koordinasyonu, otomatik model geçişi, ANN indeks çalışması, dashboard ve admin UI butonu daha sonraki ihtiyaçlara bırakılır.

## 7. İleride uygulanacak dosya ve modüller

| Dosya veya modül | Sorumluluk |
| --- | --- |
| `backend/app/rag/indexing.py` | Kaynak parça planı, tam metin hash’i, yayın geçişi ve işi aynı transaction’da planlama. |
| `backend/app/rag/jobs.py` | İş alma, koşullu tamamlama, retry ve restart kurtarması. |
| `backend/app/rag/index_cli.py` | Sürekli tüketim, tek seferlik tüketim, kapsam seçimi, dry run ve durum özeti. |
| `backend/app/rag/embeddings.py` ve Cloudflare Workers AI provider modülü | Seçilen model yapılandırması ve doğrulaması. Mevcut provider sözleşmesi kullanılır. |
| `backend/app/rag/repository.py`, `backend/app/places.py` ve ilerideki review yazıcısı | Mevcut saklama ve arama kurallarını yeniden kullanma, planlayıcıyı ortak içerik commit’ine bağlama. |
| `backend/app/models.py`, sonraki Alembic revizyonu, `compose.yaml` | Job hedefi ve zaman alanları. Sonraki revizyon, onaylı foundation migration’ının üzerine eklenir. Compose tek isteğe bağlı yerel servis sağlar. |
| `backend/tests/test_indexing_lifecycle.py` | Fake provider ve gerçek PostgreSQL ile yayın geçişi, A → B → A yarışı, silme, retry/kurtarma, işlem rollback’i ve model değişimi senaryoları. |

## 8. Mülakatta kısa açıklama

> İçeriği kaydederken PostgreSQL’e aynı transaction’da bir embedding işi yazıyorum. Tek yerel worker metni commit sonrasında vektörlüyor. Böylece admin isteğinin süresi ve başarısı modelin çalışmasına bağlı kalmıyor. Her iş kaynak metnin parmak izine ve belirli bir chunk kimliğine bağlı. Worker geç tamamlanırsa canlı kaynağı ve iş kimliğini kilit altında tekrar kontrol ediyor. Arama da güncellik ve yayın durumunu bağımsız doğruluyor. 15–30 mekan için PostgreSQL, CLI ve tek süreç yeterli. Model değişiminde kısa bir yeniden indeksleme penceresini kabul ediyorum. İki modeli paralel tutan şemayı ancak kesintisiz geçiş gerekirse eklerim.
