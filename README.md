# Mekan Değerlendirme Platformu

Kişisel mekan değerlendirmeleri için monorepo. FastAPI herkese açık mekan listeleme, arama ve detay uç noktalarını, admin için de mekan yönetimini sunar. Alembic PostgreSQL şemasını ve pgvector uzantısını hazırlar. React ve Vite, ziyaretçilere filtrelenebilir mekan listesini ve mekan detaylarını sunar.

## Docker ile yerel geliştirme

Docker Engine ve Docker Compose v2 gerekir. Depo kökünde PowerShell ile çalıştırın.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build
```

macOS veya Linux’ta kopyalama komutu `cp .env.example .env`. Örnek parola yerel geliştirme içindir. Compose veritabanı hazır olunca migration’ı çalıştırır, ardından backend başlar.

| Bileşen | Adres |
| --- | --- |
| Frontend | http://localhost:5173 |
| API canlılık kontrolü | http://localhost:8000/health |
| OpenAPI arayüzü | http://localhost:8000/docs |

Backend kodu ve `frontend/src/` konteynerlere bağlanır. Frontend bağımlılıklarını veya Vite yapılandırmasını değiştirdiğinizde `docker compose up --build frontend` çalıştırın. Ortamı durdurmak için `docker compose down` kullanın. PostgreSQL verileri Compose volume’unda saklanır.

## Yerel admin erişimi

Backend imajı hazırken depo kökünde bir token üretin.

```powershell
docker compose run --rm --no-deps backend python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Çıktıyı yerel `.env` dosyasında `ADMIN_API_TOKEN` alanına yazın ve `docker compose up -d backend` ile uygulayın. Swagger’da **Authorize** alanına token’ı girin. `.env` Git tarafından yok sayılır.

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
docker compose -p venue-mvp-check up -d --wait db
docker compose -p venue-mvp-check run --rm --no-deps --build -e RUN_POSTGRES_TESTS=1 backend sh -ec 'python -m alembic upgrade head && python -m pytest'
docker compose -p venue-mvp-check down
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

## Referanslar

[Mimari ve Git düzeni](docs/architecture.md) · [Veri modeli](docs/data-model.md) · [API sözleşmesi](docs/api-contract.md)
