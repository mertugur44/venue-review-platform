# Mekan Değerlendirme Platformu

Kişisel mekan değerlendirmeleri için monorepo temeli. FastAPI bir sağlık uç noktası ve OpenAPI arayüzü sunar. React ve Vite başlangıç ekranını açar. İlk Alembic migration’ı PostgreSQL’de platform tablolarını ve pgvector uzantısını hazırlar.

## Docker ile yerel geliştirme

Docker Engine ve Docker Compose v2 gerekir. Depo kökünde PowerShell ile çalıştırın.

```powershell
Copy-Item .env.example .env
docker compose up --build
```

macOS veya Linux’ta kopyalama komutu `cp .env.example .env`. Örnek parola yerel geliştirme içindir. Compose veritabanı hazır olunca migration’ı çalıştırır, ardından backend başlar.

| Bileşen | Adres |
| --- | --- |
| Frontend | http://localhost:5173 |
| API canlılık kontrolü | http://localhost:8000/health |
| OpenAPI arayüzü | http://localhost:8000/docs |

Backend kodu ve `frontend/src/` konteynerlere bağlanır. Frontend bağımlılıklarını veya Vite yapılandırmasını değiştirdiğinizde `docker compose up --build frontend` çalıştırın. Ortamı durdurmak için `docker compose down` kullanın. PostgreSQL verileri Compose volume’unda saklanır.

## Kontroller

Çalışan Compose ortamında backend testi ve şema kontrolü için depo kökünde çalıştırın.

```powershell
docker compose exec backend python -m pytest
docker compose exec backend python -m alembic check
```

Sadece backend testini çalıştırmak için Docker veya veritabanı gerekmez. Python 3.13 ile PowerShell’de depo kökünden çalıştırın.

```powershell
python -m venv .venv
cd backend
..\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
..\.venv\Scripts\python.exe -m pytest
```

GitHub Actions iş akışı pytest’i çalıştırır ve bir PostgreSQL/pgvector servisi üzerinde migration ile ORM şemasının uyumunu denetler.

## Docker olmadan iskeleti açma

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

Bu kurulum başlangıç ekranını ve `/health` uç noktasını açar. PostgreSQL ve migration için yukarıdaki Compose kurulumunu kullanın.

## Referanslar

[Mimari ve Git düzeni](docs/architecture.md) · [Veri modeli](docs/data-model.md) · [API sözleşmesi](docs/api-contract.md)
