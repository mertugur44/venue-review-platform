# RAG indeksleme · veritabanı izolasyonu

**Durum** · Yeni asistan mimarisinde çözülmek üzere açık. Mevcut beş AI/RAG dosyasındaki 501 vaka korundu.

İki indeksleme testi gerçek commit kullanıyor. İzleyicinin ayrı PostgreSQL bağlantısından güncel veriyi okuması ve FastAPI yaşam döngüsünde arka plan indekslemesi bu sayede sınanıyor. Her iki testin temizlik yolu Place kayıtlarını hedefliyor. Oluşturulan Venue kayıtları kalıyor.

- [test_watch_indexes_admin_creates_edits_and_publishes_without_reembedding](../../backend/tests/test_rag_backfill.py#L165) iki mekan oluşturuyor. Birinin adı daha sonra Güncel isim oluyor. Test sonunda İndekslenebilir mekan ve Güncel isim kalıyor.
- [test_production_web_service_reconciles_admin_review_changes](../../backend/tests/test_rag_backfill.py#L252) Otomatik indeks kaydını oluşturuyor. API üzerinden değerlendirmeyi sildikten sonra mekan satırı kalıyor.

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

## Geçiş için kabul ölçütü

İndeksleyicinin ayrı bağlantı ve commit davranışını koru. Teste özel geçici veritabanı kullan veya üretilen kimliklerle yalnızca test verisini temizle. Başarılı ve kesintiye uğrayan koşulardan sonra tablo sayıları başlangıç değerlerine dönmeli. Aynı veritabanında iki ardışık deneme ve karışık sıra bunu doğrulamalı. Gerçek model çağrısı gerekmez.
