# RAG indeksleme · veritabanı izolasyonu

**Durum** · 68b9911 sonrası test izolasyonu düzeltildi. [Güncel ölçümler](ci-dogrulama.md#pr-68-sonrası-doğrulama) ve aşağıdaki kesinti deneyleri yerel test ortamına aittir.

## İlk bulgu

Önceki sürümde beş AI/RAG dosyasındaki 501 vaka korundu.

İki indeksleme testi gerçek commit kullanıyor. İzleyicinin ayrı PostgreSQL bağlantısından güncel veriyi okuması ve FastAPI yaşam döngüsünde arka plan indekslemesi bu sayede sınanıyor. Her iki testin temizlik yolu Place kayıtlarını hedefliyor. Oluşturulan Venue kayıtları kalıyor.

- [test_watch_indexes_admin_creates_edits_and_publishes_without_reembedding](../../backend/tests/test_rag_backfill.py#L180) iki mekan oluşturuyor. Birinin adı daha sonra Güncel isim oluyor. Test sonunda İndekslenebilir mekan ve Güncel isim kalıyor.
- [test_production_web_service_reconciles_admin_review_changes](../../backend/tests/test_rag_backfill.py#L262) Otomatik indeks kaydını oluşturuyor. API üzerinden değerlendirmeyi sildikten sonra mekan satırı kalıyor.

## Kanıt

İlk denetimde yalnızca bu iki vaka ayrı, boş bir veritabanında çalıştı. İki test 0,58 saniyede geçti. Sonuçta places boştu ve venues içinde üç kayıt vardı. [İlk deney](rapor.md) · [Önceki iyileştirme koşuları](uygulama.md)

Son CI doğrulamasında hedefli testler sonrası dokuz iş tablosu boştu. Aynı PostgreSQL veritabanında tekrarlı backend koşularının her biri üç kayıt ekledi. Ayrı contracts veritabanı sözleşme sunucusu kapandıktan sonra boş kaldı. [Güncel ölçümler](ci-dogrulama.md)

## Yeniden üretim

Yalnızca boş, migration uygulanmış test veritabanında RUN_POSTGRES_TESTS=1 ile backend dizininden çalıştır.

~~~text
python -m pytest -q tests/test_rag_backfill.py::test_watch_indexes_admin_creates_edits_and_publishes_without_reembedding tests/test_rag_backfill.py::test_production_web_service_reconciles_admin_review_changes
SELECT name, count(*) FROM venues GROUP BY name;
SELECT count(*) FROM places;
~~~

## İzolasyon ölçütü

İndeksleyicinin ayrı bağlantı ve commit davranışını koru. Teste özel geçici veritabanı kullan veya üretilen kimliklerle yalnızca test verisini temizle. Başarılı ve kesintiye uğrayan koşulardan sonra tablo sayıları başlangıç değerlerine dönmeli. Aynı veritabanında iki ardışık deneme ve karışık sıra bunu doğrulamalı. Gerçek model çağrısı gerekmez.

## Düzeltme ve doğrulama

[committed_address](../../backend/tests/test_rag_backfill.py#L167) her test için benzersiz bir adres üretir. API yanıtından kimlik alınamasa, mekan yeniden adlandırılsa veya değerlendirme silinse bile adres değişmez. Test sonundaki tek işlem önce bu adresle ilişkili Place kayıtlarını, sonra ilgili Venue kayıtlarını siler. İzleyicinin ayrı bağlantısı, PID kontrolü, gerçek commit ve FastAPI yaşam döngüsü korunur.

- Düzeltme öncesi boş veritabanında 291 vaka geçti. Her tam koşu üç Venue kaydı bıraktı. İki ardışık koşuda sayı 3 ve 6 oldu. İlk POST commit’inden sonra yanıt okunurken kesinti verildiğinde iki test de birer Venue ve Place bıraktı. Bu veriyi içeren ayrı deney veritabanında 26 test başarısız oldu.
- Düzeltme sonrası aynı veritabanında hedefli koşu, iki indeksleme testinin tekrarı, tam koşu ve kapsam koşusu sonunda dokuz iş tablosu boştu. 4242 tohumlu karma sırada da sonuç aynıydı. Üç eski Venue kaydı bulunan ayrı bir veritabanında iki test tekrar çalıştı ve kayıt sayısı üç kaldı.
- Geçici pytest kancasıyla her iki testte HTTP 201 yanıtının JSON okuması sırasında ve ayrıca indeksleme sonrası ilk PATCH tamamlandığında KeyboardInterrupt üretildi. İzleyicide yalnızca beklenen bitiş mesajı kabul edilir. Beklenmeyen kesinti bu testte hata, yaşam döngüsü testinde pytest kesintisi olarak görüldü. Dört deneyde de dokuz tablonun tüm satırları başlangıçla aynıydı. Üç önceden var olan Venue kaydı da korundu.
- Kontrol edilen tablolar venues, places, users, photos, visits, reviews, ratings, review_chunks ve embedding_jobs. PostgreSQL dizileri işlem geri alındığında eski değerlerine dönmez. Zorla süreç sonlandırma veya makine kaybı halinde fixture temizliği çalışmayabilir. Tam katalog tarayan testler için boş ve geçici veritabanı gerekir.
