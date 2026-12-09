# Moda Yakamoz × Dolap Entegrasyon Platformu

Moda Yakamoz E-Depo'yu ürün ve stok kaynağı, Dolap'ı (ve ileride Trendyol, Hepsiburada, N11 ve kendi sitenizi) satış kanalı olarak bağlayan çok kanallı ticaret otomasyonu.

> **Önce okuyun:** [docs/FIZIBILITE_RAPORU.md](docs/FIZIBILITE_RAPORU.md). Dolap'ın satıcılara açık resmî API'si olmadığı için Dolap tarafı **yarı otomatiktir**. Sistem Dolap'a hiçbir istek göndermez ve Dolap şifrenizi istemez.

## Ne yapar?

* **E-Depo → sistem (tam otomatik):** XML/CSV feed'den ürün, varyant (beden/renk), barkod, SKU, fotoğraf, stok ve alış fiyatı okunur. Aynı ürün tekrar aktarılmaz. Bozuk feed'e karşı koruma vardır.
* **Merkezi stok defteri:** Satılabilir stok = E-Depo stoğu − rezervasyonlar − güvenlik payı. Sipariş anında satır kilidiyle rezervasyon yapılır ve tüm kanallara yansıtılır.
* **Fiyat motoru:** Kâr marjı, komisyon, vergi payı, kargo, paketleme, sabit ücret, taban fiyat ve yuvarlama uygulanır. Zararına satış engellenir.
* **Dolap İşlem Kuyruğu:** Yayınlanacak, kapatılacak, fiyatı veya stoğu değişecek ilanlar için kopyala-yapıştır hazır, önceliklendirilmiş görevler oluşturulur. Panelde tek tıkla onaylanır.
* **Sipariş yönetimi:** Rezervasyon, E-Depo'ya iletim görevi, kargo, teslim, iptal/iade ve kâr hesabı.
* **Panel (Türkçe, mobil uyumlu):** Genel Bakış, Ürün, Stok, Fiyat, Sipariş, Dolap İşlem Kuyruğu, Kanal, Senkronizasyon Geçmişi, Hata ve Uyarılar, Kâr Analizi, Sistem Ayarları.
* **Altyapı:** Celery + Redis zamanlayıcı, PostgreSQL, şifreli erişim bilgileri, 3 rol, işlem kaydı, Telegram/webhook bildirimi.

## Dizin yapısı

```
backend/
  app/
    connectors/      # kanal bağlayıcıları (feed_source, manual_channel=Dolap, sandbox, registry)
    services/        # catalog_sync, listing_sync, inventory, pricing, orders, content, alerts, jobs
    api/             # REST uçları (auth, catalog, ops)
    models.py        # veri modeli
    worker.py        # Celery görevleri ve zamanlama
    bootstrap.py     # ilk kurulum
  samples/           # SENTETİK test feed'leri (gerçek ürün değildir)
  tests/             # pytest (33 test)
frontend/            # Next.js paneli
docs/                # fizibilite raporu
docker-compose.yml
```

## Canlı kurulum (Docker)

```bash
cp .env.example .env              # POSTGRES_PASSWORD, APP_MASTER_KEY, APP_JWT_SECRET doldurun
docker compose up -d --build
docker compose exec api python -m app.bootstrap --admin-email siz@ornek.com   # parola sorulur
```

Panel `127.0.0.1:3000` adresinde açılır. İnternete Caddy veya Nginx ile **HTTPS** üzerinden açın (`APP_COOKIE_SECURE=true`). Uptime izleme için `GET /api/health` ucunu kullanın.

> `APP_MASTER_KEY` kaybolursa şifreli erişim bilgileri çözülemez. Güvenli bir yerde yedekleyin.

## Geliştirme ortamı

```bash
# PostgreSQL ve Redis çalışıyor olmalı
cd backend && pip install -r requirements.txt
export APP_MASTER_KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
python -m app.bootstrap --admin-email admin@local
uvicorn app.main:app --reload --port 8000
celery -A app.worker worker -B --loglevel=info      # ayrı terminalde
cd ../frontend && npm install && npm run dev        # http://localhost:3000
```

Testler `entegre_test` veritabanını kullanır:

```bash
cd backend && python -m pytest -q
```

## İlk kullanım adımları

1. **Kanal Yönetimi → Moda Yakamoz E-Depo:** feed adresini girin (şifreli saklanır) veya XML/CSV dosyası yükleyin.
2. **Bağlantıyı test et:** okunan örnek ürünleri kontrol edin. Alanlar boş geliyorsa "Alan eşlemesi" bölümünden XML etiketlerini düzeltin.
3. **Şimdi senkronize et.**
4. **Fiyat Yönetimi → Dolap:** güncel komisyon, kargo ve marjınızı girin. Önizlemeden kontrol edin.
5. **Kanal Yönetimi → Dolap:** taslak ilanları inceleyip "Tüm taslakları yayınla" deyin.
6. **Dolap İşlem Kuyruğu:** başlık, açıklama ve fotoğrafları Dolap'a aktarın, ilan numarasını girip "Dolap'ta yaptım" deyin.
7. Dolap'tan sipariş gelince **Sipariş Yönetimi → Dolap siparişi gir.** Stok anında ayrılır.

## Yeni kanal eklemek

`backend/app/connectors/` altında `SalesConnector`'dan türeyen bir sınıf yazın. `apply()` yayın/fiyat/stok/içerik/durdurma işlemlerini, `fetch_orders()` siparişleri karşılar. Sınıfı `registry.py`'ye ekleyip bir `Channel` kaydı oluşturun. Stok rezervasyonu, fiyat motoru, uyarılar ve panel değişmeden çalışır.
