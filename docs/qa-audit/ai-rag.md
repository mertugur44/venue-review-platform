# Asistan ve RAG · b5fbe88

**CI aşaması.** [Ayrı izolasyon kaydı](rag-izolasyonu.md) yeni mimaride çözülmesi gereken iki testin yeniden üretim adımlarını içerir. [Son ölçümler](ci-dogrulama.md)

**Uygulama sonrası durum.** Beş AI/RAG test dosyası ve 501 vaka korundu. İki indeksleme testinin bıraktığı üç kayıt her tam koşuda yeniden gözlendi. Çözüm yeni asistan mimarisinde ele alınacak. [Güncel ölçümler](uygulama.md)

**501 vaka, 155 işlev, 5 dosya.** 424 PostgreSQL, 3 Redis, 24 bağımsız ASGI, 50 yerel vaka. Tam koşu ve karıştırılmış koşu geçti. Profilde toplam 22,588 sn. Bu grup backend vakalarının %78,0’ını kapsıyor. Model doğruluğu ölçülmedi. Asistanın yeniden yazıldığı worktree ile test değişiklikleri ayrı tutulmalı.

## Korunan davranışlar

| Dosya | Vaka | Koruma ve sınırlar |
|---|---:|---|
| test_assistant_contract.py | 325 | HTTP hata biçimi, giriş doğrulama, kaynak sınırı, puan, filtre, çok turlu bağlam, seçeneklerin tükenmesi, kanıtın yeniden doğrulanması, alıntı ve güvenli geri dönüş. FakeEmbedding sabit üç boyutlu vektör döndürür. Gerçek SQL ile sıralama ve görünürlük sınanır. Doğal dil benzerliği ölçülmez. |
| test_hosted_rag.py | 143 | Sağlayıcı istek biçimi, TLS adresi ve HTTP hata sınırları, araç yetkisi, model yanıtı doğrulaması, alternatifler, çoklu değerlendirme ve Türkçe dil çeşitleri. JsonEndpoint.post ve HTTPSConnection dublörleri var. Gerçek servis bağlantısı yok. |
| test_semantic_search.py | 18 | Gerçek pgvector sıralaması, farklı mekanlar, tarihsel yorumlar, kaynak parmak izi, içerik manipülasyonu, boyut, sonlu sayı ve normalizasyon. 10 PostgreSQL ve 8 yerel vaka. |
| test_rag_backfill.py | 8 | İndeksleme, yeniden kullanım, model değişimi, taslak, eski içerik, kısmi hata, gerçek commit’ler, arka plan indeksleyici ve düzenleme sırasında sonuç iptali. Dış embedding yerine FakeProvider. |
| test_assistant_rate_limit.py | 7 | Redis kotası, gerçek pencere sonu, sekiz eşzamanlı istekten üçünün kabulü, hata halinde 503, güvenilir proxy. respond dublörü kota sonrası servis çağrısını sayıyor. |

Ek sınırlar test_security.py:27–61, test_venue_workflow.py:212 ve test_multi_review.py:46 ile :120 içinde. RAG listesi dosya bazlı olduğundan bu kontroller ana uygulama sayımında. Eski ve yeni mimari arasındaki karşılaştırmada bu bağlantılar da izlenmeli.

## Örtüşme ve dublörlerin değeri

- **Kaynağın güncelliği.** test_semantic_search:155–200, test_assistant_contract:152–190, :1778 ve :1926 aynı riski farklı katmanlarda sınar. SQL filtrelemesi, asistanın hiç üretim başlatmaması, embedding sırasında ve üretim sonrasında değişen kaynağın yeniden kontrolü ayrı korunmalı. Ortak örnek veriler kullanılabilir.
- **Dil matrisi.** test_assistant_contract:954, 22 mesajı boş nesne ve null bağlamıyla çaprazlıyor. 44 vaka aynı 422, aralık mesajı ve sıfır sağlayıcı çağrısını bekliyor. Yeniden yazım sonrasında her iki bağlamın yolunu bir temsilî örnekte, kalan ifadeleri ayrıştırıcı düzeyinde korumayı değerlendir. Negatif sayı, sözcükle sayı, oran, aralık ve ondalık gösterimleri ayrı tut. :1254’teki 28, test_hosted_rag:1091’deki 20 ve :958’deki 16 vaka için de benzer inceleme yapılabilir. Dört grup toplam 108 vaka. Türkçe ek, imla, noktalama, olumsuzluk ve bağlam varyantları için regresyon kaydı tut.
- **Sıralama.** test_assistant_contract:1380 ve test_hosted_rag:958, :1432 arasında kategori ve üst limit örtüşüyor. Yayın filtresi, benzersiz mekan, açık adet ve çıkarım yapılmaması farklı sözleşmeler. test_hosted_rag:958’de bütün eşleşen mekanlar aynı yardımcıyla oluşturuluyor. Farklı puan ve ters ekleme sırası ile sıralamayı belirginleştir.
- **Dublör sınırı.** test_hosted_rag:384–451, gerçek adaptörün dışarı gönderdiği yöntemi, yetkilendirme başlığını, şemayı ve kesik gövdeyi inceliyor. Bu sınır değerli. :570’te dublörün kendi final metniyle eşitlik kontrolü tek başına zayıf. Önceki araç çıktısının kullanılması, kapsam dışı çağrının reddi ve son tarih kontrolleri daha güçlü. :617 kontrollü saat örneği.
- **Kırılganlık.** test_assistant_contract:1706, :1719, :1828 ve :1891 tam Türkçe metin ve emojiye bağlanıyor. Metin ürün sözleşmesiyse temsilî örneği koru. Diğerlerinde kaynak, puan, doğru kategori, uydurulmuş bilgi yokluğu ve geri dönüş statüsünü doğrula. Sağlayıcı çağrı sayısını yalnızca maliyet, kota, güvenlik ve tekrar kuyruğu gibi davranışlarda sabitle.
- **Altyapı.** test_rag_backfill:165 ve :252 farklı süreç/bağlantı yollarını koruyor. İki testin birlikte çalışması üç kalıcı venue oluşturdu. Gerçek commit ve temizlik sınırını izole et. :252’de 3 saniye süreli polling yük altında hassas. test_assistant_contract:1894 içindeki 50 ms üretim bütçesi ve test_assistant_rate_limit:107 içindeki 1,05 sn bekleme için ilk denemedeki zaman aşımını kaydet. Karışık sırada hata görülmedi.
- **Zayıf doğrulama.** test_assistant_contract:340–355 hizmet hatası için yalnızca detail kelimesini dışlıyor. Hata kodunun yanında iç hata metninin, kimlik bilgisinin ve özel yorumun yanıt ve günlüklerde bulunmadığını ayrı doğrula. :1770 yalnızca 422 bekliyor. Hata kodunu ve sağlayıcıya ulaşılmadığını da doğrula. test_hosted_rag:1628’de günlük işleyicisi yapısı yerine gözlenebilir kayıt ve gizlilik sözleşmesine odaklan.
- **Eksik yollar.** IPv6 /64 ve IPv4 eşlenmiş adresler, global/istemci pencere sıfırlama, eksik Content-Length ile akışta boyut sınırı, sağlayıcı gecikmesi, bozuk dış yanıt ve iptal sonrası kaynak temizliği. app/assistant/rate_limit.py dal kapsamı 23/36. app/rag/index_cli.py satır kapsamı 20/53. CLI ve operasyonel hata yollarını hizmet testlerinden ayır.

## Yeniden yazım sonrası karar ölçütleri

Kamuya açık API sözleşmesi, yetki, kaynak gizliliği, doğru değerlendirme kimliği, güncel kanıt, kota, hatada geri dönüş ve yan etkiler korunmalı. Eski mimarinin araç sırası, istem biçimi, dahili çağrı sayıları ve metin şablonları için yeni karşılığın varlığı incelenmeli. Bir test ancak eski kod yolu kalktıysa ve davranışın yeni karşılığı doğrulanıyorsa kaldırma adayı olabilir. AI testleri için karar, yeniden yazımın tamamlanmasına bağlı.

## Gerçek model değerlendirmesi

[Mevcut değerlendirme düzeni](../../backend/evaluation/README.md) 50 ana ve 14 ayrı ifade örneği, dondurulmuş katalog ve çok turlu geçmiş kullanıyor. [Bağımsız çalışma](../../backend/evaluation/independent-report.md) farklı bir revizyonu inceliyor. Önceki skorlar bu commit’in ölçümü olarak kullanılmamalı. Yerel sağlayıcısız ve simüle edilmiş zaman aşımı senaryoları ayrı raporlanmalı.

- Her PR’da çevrimdışı sözleşme, sahte sağlayıcı, gerçek PostgreSQL/pgvector ve Redis. Uygulamanın veri sınırları ve hata davranışı için kanıt sağlar.
- Model, istem, embedding veya sıralama değişiminde ayrıca onaylanmış bütçeyle gerçek sağlayıcı değerlendirmesi. Model ve sürüm, commit, katalog özeti, koşu tarihi, varsayımlar ve limitler kaydedilmeli. Bu denetimde gerçek sağlayıcı kullanılmadı.
- Donmuş vaka seti, bağımsız örnekler ve yeni görülmemiş ifadeler ayrı raporlanmalı. Geliştirme sırasında kullanılan örnekler bağımsız ölçümden çıkarılmalı. Çok turlu vaka geçmişi ve doğru mekan sırası korunmalı.
- Sıralama ve kaynak isabeti, doğru çekimserlik, yanlış iddia, yanlış atıf, gizli veri, gecikme p50/p95, kota, zaman aşımı, maliyet ve tekrar denemeler ayrı ölçülmeli. Eksik sonuçlar ve servis hataları paydadan sessizce çıkarılmamalı. Belirsiz öznel yanıtlar insan incelemesi gerektirir.
- Dış servis durumunu, model kalitesini ve deterministik test sonuçlarını ayrı yayınla. Kritik gizlilik veya kanıt ihlalinde sürüm kararını durdur.

Test değiştirme, kaldırma ve sağlayıcı çağrısı için bu raporda uygulama yapılmadı.
