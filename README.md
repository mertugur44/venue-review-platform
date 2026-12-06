# Mekan Değerlendirme Platformu

Kişisel mekan değerlendirmeleri için monorepo. FastAPI herkese açık mekan listeleme, arama ve detay uç noktalarını, admin için de mekan yönetimini sunar. Alembic PostgreSQL şemasını ve pgvector uzantısını hazırlar. React ve Vite, ziyaretçilere filtrelenebilir mekan listesini ve mekan detaylarını sunar.

## Docker ile yerel geliştirme

Varsayılan `RAG_MODE=local`. Chat ve indeksleyici aynı YTÜ embedding modelini kullanır. Yanıt planı yerel llama.cpp ve Qwen ile üretilir.

Docker Engine ve Docker Compose v2 gerekir. İlk kurulumda `.env.example` dosyasını `.env` olarak kopyalayın. Örnek PostgreSQL parolası yerel geliştirme içindir.

`.env` içinde `RAG_EMBEDDING_CACHE_PATH` değerini YTÜ modelini içeren mevcut Hugging Face `hub` cache dizinine, `RAG_LLM_MODEL_PATH` değerini mevcut Qwen2.5-0.5B-Instruct Q4_K_M GGUF dosyasına ayarlayın. Windows yollarında `/` kullanın. Docker kaynakları salt okunur bağlar. GGUF dosyası eksikse veya boşsa `docker compose logs llm` çıktısı `RAG_LLM_MODEL_PATH` ayarını işaret eder. Model ve cache varsayılan olarak `models/` altında aranır. [Model dosyaları](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) · [Embedding modeli](https://huggingface.co/ytu-ce-cosmos/modernbert-tr-embed)

```powershell
docker compose up -d --build
docker compose ps -a
```

Compose veritabanı hazır olunca migration’ı çalıştırır. Backend ve 30 saniyelik indeksleyici aynı CPU PyTorch ve Sentence Transformers imajını kullanır. Yerel llama.cpp, Qwen modelini diskten yükler ve backend’in model ağı üzerinden `http://llm:8080` adresinde dinler. LLM portu host’a açılmaz. `RAG_LLM_MODEL` servis ve istemci alias’ını birlikte ayarlar. `RAG_LLM_TIMEOUT_SECONDS` isteğe bağlıdır. Modelin yüklenmesi veya bağlantı sorunları için `docker compose logs llm indexer backend` kullanın.

| Bileşen | Adres |
| --- | --- |
| Frontend | http://localhost:5173 |
| API canlılık kontrolü | http://localhost:8000/health |
| OpenAPI arayüzü | http://localhost:8000/docs |

Backend kodu ve `frontend/src/` konteynerlere bağlanır. Frontend bağımlılıklarını veya Vite yapılandırmasını değiştirdiğinizde `docker compose up --build frontend` çalıştırın. Ortamı durdurmak için `docker compose down` kullanın. PostgreSQL verileri ve yüklenen fotoğraflar ayrı Compose volume’larında saklanır.

## Hosted RAG

`RAG_MODE=production` aynı chat endpoint’ini, pgvector aramasını, puan filtrelerini ve kanıt doğrulamasını kullanır. Embedding ve yanıt planı OpenAI uyumlu HTTP sağlayıcılarından gelir. Dockerfile’ın `production` hedefi yalnız backend bağımlılıklarını kurar. Compose production dosyası llama.cpp servisini varsayılan olarak başlatmaz ve model dosyalarını bağlamaz.

```powershell
docker compose --project-name tadimetre-production --env-file .env.production -f compose.yaml -f compose.production.yaml up -d --build
```

Bu komut için Compose 2.24.4 veya üstü gerekir. `.env.example` dosyasından başlayıp `.env.production` dosyasında veritabanı ve hosted ayarlarını tamamlayın. Bu dosyayı Git’e eklemeyin. Komut ayrı bir Compose projesi ve veritabanı birimi kullanır. Aynı makinede çalıştırırken yerel ortamı durdurun veya farklı portlar ayırın. İndeksleyici, etkin model kimliğine göre embeddingleri yeniden oluşturur. Model değişiminden sonra önerileri açmadan önce ilk backfill’in tamamlandığını kontrol edin.

Render’da Docker Command alanını boş bırakın. Production imajının varsayılan komutu önce `python -m alembic upgrade head` çalıştırır. Migration başarısız olursa Uvicorn başlamaz. Compose aynı migration’ı ayrı `migrate` servisiyle uygular ve backend’i başarıdan sonra başlatır.

| Değişken | Kullanımı |
| --- | --- |
| `RAG_MODE` | `local` veya `production`. |
| `RAG_HOSTED_EMBEDDING_BASE_URL`, `MODEL`, `API_KEY`, `DIMENSIONS` | `RAG_HOSTED_EMBEDDING_` önekli dört zorunlu ayar. Base URL API önekini içerir. Boyut modelin döndürdüğü vektör boyutudur. |
| `RAG_HOSTED_EMBEDDING_REVISION`, `QUERY_PREFIX`, `DOCUMENT_PREFIX` | Aynı önekli isteğe bağlı model sürümü ve metin önekleri. Sağlayıcı bir model alias’ının ağırlıklarını değiştirdiğinde revision’ı güncelleyip yeniden indeksleyin. |
| `RAG_HOSTED_EMBEDDING_MAX_INPUT_BYTES`, `TIMEOUT_SECONDS` | Varsayılanlar 8192 UTF-8 bayt ve 10 saniye. Bayt sınırını seçilen modelin giriş kapasitesine göre ayarlayın. |
| `RAG_HOSTED_LLM_BASE_URL`, `MODEL`, `API_KEY` | `RAG_HOSTED_LLM_` önekli ayarlar. URL boşsa doğrulanmış kartlar `retrieval_only` olarak döner. |
| `RAG_HOSTED_LLM_RESPONSE_FORMAT`, `TIMEOUT_SECONDS` | Varsayılanlar `json_object` ve 8 saniye. JSON şeması destekleyen servislerde `json_schema` seçilebilir. |
| `RAG_HOSTED_LLM_REASONING_EFFORT`, `MAX_COMPLETION_TOKENS` | Varsayılanlar `low` ve 256. Token bütçesi modelin muhakeme ve yanıt tokenlarını kapsar. |

Base URL örneği `https://provider.example/v1`. Adaptörler bu öneke `/embeddings` veya `/chat/completions` ekler. Hosted modda indekslenen yorum parçaları ve semantik sorgular embedding sağlayıcısına, kullanıcı sorusu ve doğrulanmış kaynak parçaları LLM sağlayıcısına gönderilebilir. API anahtarlarını yalnız backend ve indeksleyiciye sağlayın.

### Mekan Asistanı istek sınırı

Production’da her backend örneğine aynı `REDIS_URL` değerini verin. Render Key Value ve Redis uyumlu sağlayıcıların `redis://` veya `rediss://` adresleri kullanılabilir. Varsayılan sınırlar istemci başına 60 saniyede 10, tüm istemciler için 24 saatte 1.000 istektir. `.env.example` içindeki `RAG_ASSISTANT_*RATE_LIMIT*` değişkenleri bu sınırları ve pencereleri ayarlar. Redis penceresi ilk kabul edilen istekle başlar. Sınır aşılırsa chat HTTP 429 ve `Retry-After` döner.

Chat, Uvicorn’un belirlediği istemci IP’sini kullanır. IPv6 adresleri /64 ağına göre gruplanır. Proxy arkasında `FORWARDED_ALLOW_IPS` yalnız doğrulanmış proxy IP veya CIDR aralıklarını içermeli. Joker değeri kullanmayın. Güvenilir proxy ayarı yoksa aynı ingress bağlantısından gelen istemciler kotayı paylaşabilir.

Redis yapılandırılmış fakat erişilemiyorsa yalnız chat geçici olarak HTTP 503 ve `Retry-After` döndürür. Böylece istekler ücretli AI sağlayıcısına ulaşmaz. Production’da `REDIS_URL` boşsa önceki süreç içi sınırlar uygulanır. Bu durumda her backend örneğinin kotası ayrıdır.

Yerelde mevcut Compose komutu çalışmaya devam eder. Redis’i denemek için `.env` içinde `REDIS_URL=redis://redis:6379/0` ayarlayıp `docker compose --profile redis up -d --build` çalıştırın. Redis portu host’a açılmaz.

### Backend çalışma modu

Normal kullanımda backend hot reload kapalıdır.

```powershell
docker compose up -d
```

Geliştirme sırasında backend kaynak değişikliklerini otomatik uygulamak için:

```powershell
docker compose -f compose.yaml -f compose.dev.yaml up -d
```

Dev modu yalnızca konteynerdeki `/app/app` kaynak dizinini izler. Production’da kod güncellemeleri yeni imajın dağıtılması ve konteynerin yeniden oluşturulmasıyla devreye girer.

## Yerel admin erişimi

Depo kökünde yerel ortamı hazırlayın ve admin şifresinin scrypt özetini oluşturun. Komut şifreyi terminalde gizli olarak sorar ve `ADMIN_PASSWORD_HASH=…` satırını üretir.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose build backend
docker compose run --rm --no-deps backend python -m app.admin_password
```

Git tarafından yok sayılan `.env` dosyasında `ADMIN_USERNAME` alanına seçtiğiniz kullanıcı adını girin ve boş `ADMIN_PASSWORD_HASH` satırını komutun çıktısıyla değiştirin. Yerel HTTP için `ADMIN_COOKIE_SECURE=false` kullanılır. `docker compose up --build` ile servisleri başlatın, ardından [admin girişini](http://localhost:5173/admin/login) açın. Şifre olarak komutta girdiğiniz değeri kullanın.

Oturum en çok sekiz saat sürer ve backend yeniden başladığında kapanır. `ADMIN_API_TOKEN` mevcut yerel API istemcilerinde isteğe bağlı kullanılabilir. Admin paneli kullanıcı adı ve şifreyle çalışır.

Yeni mekan formu **Taslak** seçili açılır. Zorunlu mekan alanları doldurulduktan sonra taslak kaydedilebilir ve admin önizlemesinde incelenebilir. Fotoğraflar JPEG, PNG veya WebP olabilir. Galeri sınırı 30 fotoğraf, dosya sınırı 8 MiB, tek tarayıcı kaydındaki yeni dosyaların toplam sınırı 47 MiB’dir. Görseller WebP olarak saklanır. Galeri değişiklikleri **Kaydet** ile uygulanır.

## Yerel embedding backfill

PostgreSQL migration’ları uygulanmış olmalıdır. Windows’taki AI ortamı CLI’ı host üzerinde çalıştırabilir. Compose kullanıyorsanız aşağıdaki isteğe bağlı override, veritabanını yalnızca loopback üzerinde yayınlar. `POSTGRES_USER`, `POSTGRES_DB` ve `POSTGRES_PASSWORD` değerlerini terminalde Compose veritabanınızla eşleştirin.

```powershell
docker compose -f compose.yaml -f compose.embedding.yaml up -d --wait db
docker compose -f compose.yaml -f compose.embedding.yaml run --rm --build migrate
$env:POSTGRES_HOST = '127.0.0.1'
$env:POSTGRES_PORT = '15432'
cd backend
python -m app.rag.index_cli --download
python -m app.rag.index_cli
```

Komutları AI ortamının Python’uyla çalıştırın. Eksik bağımlılıklar için o ortamda `requirements-embedding.txt` dosyasını kullanın. `--download` herkese açık model ağırlıklarını önbelleğe almak içindir. Sonraki çalıştırmalar yerel önbelleği kullanır. Varsayılan model `ytu-ce-cosmos/modernbert-tr-embed`. `RAG_EMBEDDING_MODEL` ve isteğe bağlı `RAG_EMBEDDING_REVISION` ile repository ve revision seçilir. Modelin tanımladığı sorgu ve belge prompt’ları, gerekiyorsa `RAG_EMBEDDING_QUERY_PROMPT` ve `RAG_EMBEDDING_DOCUMENT_PROMPT` ile değiştirilebilir. `--device cpu` CPU kullanımını zorlar. Varsayılan cihaz seçimi kullanılabilir CUDA’yı tercih eder.

İsteğe bağlı `--place <id>` yalnızca o mekanı ve tarihsel yorumlarını tarar. CLI aynı kaynak ve model için geçerli parçaları yeniden kullanır. Yeni embedding hazırlanıp canlı kaynak tekrar doğrulandıktan sonra eski parçaları değiştirir. Kaynak boşaldığında eski parçaları temizler. Hata veya eşzamanlı değişiklik varsa komut sıfırdan farklı kod döndürür ve tekrar çalıştırılabilir. Model değişikliğinde her parça için tek vektör saklandığı için tam backfill’i semantik arama kapalıyken çalıştırın.

Compose `indexer` servisi başlangıçta ve ardından her 30 saniyede commit edilmiş yayın ve yorum değişikliklerini tarar. Geçerli embedding’leri yeniden kullanır. Manuel backfill ile aynı veritabanı kilidini paylaştığı için manuel komuttan önce `docker compose stop indexer`, komut tamamlanınca `docker compose start indexer` çalıştırın.

### Docker dışında Mekan Asistanı

Aynı AI ortamı, model ayarları ve PostgreSQL bağlantısıyla `backend` dizininden `python -m uvicorn app.main:app --port 8001` çalıştırın. `POST /api/v1/assistant/chat` ilk semantik istekte önbellekteki embedding modelini yükler. Embedding modeli kullanılamadığında semantik istekler 503 döner. [Mekan Asistanı API sözleşmesi](docs/assistant-api-contract.md)

Grounded yanıt üretmek için aynı makinede yerel bir GGUF instruct modeli `llama-server` ile başlatın. Sunucu model dosyasını diskten yükler. [llama.cpp sunucu belgeleri](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

```powershell
llama-server -m 'C:\models\instruct.gguf' --host 127.0.0.1 --port 8080 --alias venue-assistant --parallel 1
```

Backend’i çalıştırdığınız terminalde aşağıdaki değişkeni ayarlayın. Sunucu alias’ı farklıysa `RAG_LLM_MODEL` ile eşleştirin. İsteğe bağlı `RAG_LLM_TIMEOUT_SECONDS` varsayılan 8 saniyedir ve en fazla 60 olabilir. Backend ve model sunucusu aynı loopback adres alanını paylaşır. `RAG_LLM_URL` boşsa veya üretim başarısız olursa endpoint doğrulanmış kaynakları `retrieval_only` olarak sunar.

```powershell
$env:RAG_LLM_URL = 'http://127.0.0.1:8080'
python -m uvicorn app.main:app --port 8001
```

## Kontroller

Çalışan Compose ortamında backend testi ve şema kontrolü için depo kökünde çalıştırın.

```powershell
docker compose exec backend python -m pytest
docker compose exec backend python -m alembic check
```

Sağlık ve admin kimlik kontrolü testleri veritabanı olmadan çalışır. Python 3.13 ile PowerShell’de depo kökünden çalıştırın.

```powershell
python -m venv .venv
cd backend
..\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
..\.venv\Scripts\python.exe -m pytest
```

API ve migration entegrasyon testleri için boş bir PostgreSQL veritabanı kullanın. Aşağıdaki Compose proje adı ayrı bir test veritabanı oluşturur.

```powershell
docker compose --env-file .env.example -p venue-mvp-check up -d --wait db
docker compose --env-file .env.example -p venue-mvp-check run --rm --no-deps --build -e RUN_POSTGRES_TESTS=1 migrate sh -ec 'python -m alembic upgrade head && python -m pytest && python -m alembic check'
docker compose --env-file .env.example -p venue-mvp-check down
```

GitHub Actions entegrasyon testlerini kendi PostgreSQL/pgvector servisi üzerinde çalıştırır ve şema uyumunu denetler.

## Docker olmadan frontend’i açma

Yukarıdaki Python ortamını kurduktan sonra `backend/` dizininde API’yi başlatın.

```powershell
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Node.js 24 ile ayrı bir terminalde depo kökünden frontend’i başlatın.

```powershell
cd frontend
npm ci
npm run dev
```

Vite, mekan API isteklerini varsayılan olarak `http://127.0.0.1:8000` adresine iletir. API farklı bir adreste çalışıyorsa frontend’i başlatmadan önce `API_PROXY_TARGET` ortam değişkenini ayarlayın. Mekanları listelemek için API’nin migration’ları uygulanmış bir PostgreSQL veritabanına bağlı olması gerekir. PostgreSQL kurulumu için yukarıdaki Compose adımlarını kullanabilirsiniz.

Docker dışında admin kullanımı için backend terminalinde `python -m app.admin_password` ile özeti üretip `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH` ve yerel HTTP için `ADMIN_COOKIE_SECURE=false` ortam değişkenlerini ayarlayın. Fotoğraflar varsayılan olarak backend’in çalışma dizinindeki `.local-photos/` içine yazılır. Farklı bir dizin için `PHOTO_STORAGE_DIR` kullanılabilir.

## Referanslar

[Mimari ve Git düzeni](docs/architecture.md) · [Veri modeli](docs/data-model.md) · [API sözleşmesi](docs/api-contract.md)
