# Teknik Fizibilite Raporu — Moda Yakamoz E-Depo × Dolap Entegrasyonu

Tarih: 9 Aralık 2026 · Durum: Aşama 1–8 tamamlandı. Gerçek hesaba geçiş (Aşama 9) sizin onayınızı bekliyor.

---

## 1. Kısa cevaplar

| Soru | Cevap |
|---|---|
| **1. E-Depo'dan ürün ve stok nasıl alınır?** | **Mümkün.** Moda Yakamoz'un ücretli bir **XML bayilik** paketi var. Ürün, varyant, stok ve fiyat bu XML feed'den okunur. Feed'in alan adları kamuya açık değil. Bu yüzden sistem alan eşlemesini panelden ayarlanabilir yaptı. Feed adresi yoksa E-Depo'dan indirilen XML/CSV dosyası da yüklenebilir. |
| **2. Dolap'a ürün yükleme, fiyat/stok güncelleme ve sipariş takibi nasıl yapılır?** | **Resmî yoldan tam otomatik yapılamaz.** Dolap'ın satıcılara açık, belgelenmiş bir API'si bulunamadı. Gizli API, bot veya şifre paylaşımı gerektiren yöntemler kullanılmadı (sizin kuralınız ve Dolap kuralları gereği). Bunun yerine sistem Dolap'ta yapılacak her işlemi hazırlar ve önceliklendirir. İşlemi Dolap uygulamasında siz yaparsınız, panelde tek tıkla onaylarsınız. |
| **3. Kesintisiz ve güvenilir otomasyon mümkün mü?** | **E-Depo tarafı ve merkezi stok/fiyat/rezervasyon tamamen otomatik.** Dolap tarafı **yarı otomatik**: sistem karar verir ve hazırlar, uygulamayı siz yaparsınız. Dolap resmî API erişimi verirse yalnızca tek bir bağlayıcı dosyası değişir ve Dolap da tam otomatiğe geçer. Trendyol, Hepsiburada ve N11'in resmî API'leri var; bu kanallar eklendiğinde tam otomatik çalışırlar. |

---

## 2. Aşama 1: Moda Yakamoz E-Depo incelemesi

**Araştırma yöntemi:** Bu geliştirme ortamının ağ politikası `modayakamoz.com`, `dolap.com` ve `zhoes.com.tr` adreslerine doğrudan erişime izin vermiyor (DNS engeli). Bulgular arama motoru sonuçlarından derlendi. Bayi paneline hiç giriş yapılmadı; şifreniz istenmedi.

| Yöntem | Bulgu |
|---|---|
| Resmî REST API | Kamuya açık bir API dokümanı bulunamadı. |
| **XML feed** | **Var.** "XML Bayilik & Stoksuz Satış" paketi. Moda Yakamoz kendi depodan, bayinin markasıyla gönderim yapıyor (dropshipping). Varyant stokları feed'de taşınıyor; Moda Yakamoz'un blogu "bir beden tükendiğinde mağazanızda otomatik kapanır" diyor. |
| JSON feed | Bulunamadı. |
| CSV/Excel dışa aktarım | Doğrulanamadı. Sistem CSV yüklemeyi destekliyor. |
| Webhook | Bulunamadı. Bu yüzden periyodik okuma yapılıyor (varsayılan 15 dk). |
| Diğer | ShopPHP, desteklenen XML entegrasyonları arasında "Modayakamoz"u listeliyor. Feed'in standart bir biçimde olduğu tahmin ediliyor. |

**Ücret:** Kaynaklar çelişkili. Bir sayfada "tek seferlik XML ücreti, yıllık ücret yok" yazıyor. Başka bir sayfada "XML ücreti + yıllık entegrasyon ücreti" yazıyor ve bir yerde yılda 16.000 TL geçiyor. **Ödeme yapmadan önce Moda Yakamoz'dan yazılı teyit alın. Bu sistem için ek bir entegratör ücreti gerekmez.**

**Önemli tespit:** Moda Yakamoz stoğu tüm bayilerle **ortak**. Feed iki okuma arasında başka bir bayi son ürünü satabilir. Bu yüzden sistemde **güvenlik payı** var (varsayılan 1 adet; Ayarlar'dan değiştirilebilir).

## 3. Aşama 2: Dolap entegrasyon imkânları

| Konu | Bulgu |
|---|---|
| Resmî satıcı API'si | **Bulunamadı.** Trendyol'un geliştirici portalında da Dolap uç noktası görülmedi (siteye doğrudan erişilemedi; arama sonuçlarına göre). |
| Dolap Butik programı | Var. Ücretsiz. Şahıs şirketi veya Ltd./A.Ş. olmak ve en az 10 ürün yüklemek gerekiyor. |
| Ticari/Profesyonel satıcı | Aynı üründen çok sayıda yükleyen hesaplar "ticari satıcı" sayılıyor ve vergi levhası isteniyor. Yeni ürünü toplu satacağınız için **Butik/kurumsal hesap gerekli.** |
| Bot ve otomasyon | Dolap kuralları satış veya etkileşim için bot hesap açmayı yasaklıyor. Bu hesaplar ve ilişkili hesaplar kalıcı olarak kapatılıyor. |
| Platform dışına yönlendirme | Yasak (link, telefon, harici ödeme). Sistem açıklamalardan link, e-posta ve telefonları **otomatik temizliyor.** |
| Üçüncü taraf araçlar | **Zhoes**, Dolap ve Gardrops için REST API ve webhook sunduğunu söylüyor. Bunun Dolap'la resmî bir ortaklık mı olduğu, yoksa hesap şifresiyle tarayıcı otomasyonu mu yaptığı doğrulanamadı. GitHub'da Dolap'ın iç API'sini trafik dinleyerek (Burp Suite) çıkaran bir proje var. **Bu yöntem kullanılmadı ve önerilmiyor.** Apify'daki araç yalnızca veri kazıyor. |

**Sonuç:** Şartlarınızı karşılayan bir yöntemle (resmî, şifre paylaşmadan, kuralları ihlal etmeden) Dolap'a programla yazmak bugün mümkün görünmüyor.

## 4. Aşama 3: Kesinleşen bağlantı yöntemi

```
 Moda Yakamoz E-Depo ──XML feed (15 dk)──▶ ┌────────────────────────────┐
   (kaynak: ürün/stok/alış)                │  Merkezi defter (PostgreSQL)│
                                           │  ürün · varyant · rezerv   │
 Dolap ◀── İşlem Kuyruğu (siz uygularsınız)│  fiyat motoru · ilan durumu │
   siparişler panelden girilir ───────────▶│                            │
 Trendyol/HB/N11 (ileride) ◀──resmî API───▶└────────────────────────────┘
```

### Neler otomatik, neler değil?

| İşlem | E-Depo | Dolap (bugün) | Resmî API'li kanal |
|---|---|---|---|
| Ürünleri algılama ve aktarma | ✅ Otomatik | — | — |
| Başlık/açıklama/fotoğraf/beden/renk hazırlama | — | ✅ Otomatik hazırlanır | ✅ |
| İlanı yayınlama | — | 🟡 Kopyala-yapıştır hazır görev; siz yayınlarsınız (~1 dk/ilan) | ✅ Otomatik |
| Aynı ürünü iki kez yayınlamama | — | ✅ Veritabanı kısıtı | ✅ |
| Stok takibi ve hesaplama | ✅ | ✅ Otomatik hesaplanır | ✅ |
| Stok sıfırlanınca satışı durdurma | — | 🟡 **Acil** görev + bildirim; siz kapatırsınız | ✅ Otomatik |
| Fiyat hesaplama (marj, komisyon, kargo, taban fiyat, zarar engeli) | ✅ | ✅ | ✅ |
| Fiyatı kanala aktarma | — | 🟡 Görev | ✅ Otomatik |
| Sipariş okuma | — | 🟡 Panelden girilir (~30 sn) | ✅ Otomatik |
| Sipariş anında stok rezervasyonu ve diğer kanallara yansıtma | ✅ | ✅ Otomatik | ✅ |
| Siparişi tedarikçiye iletme | 🟡 E-Depo sipariş API'si doğrulanamadı; görev oluşturulur | | |
| İptal/iade ve rezervasyonun serbest bırakılması | ✅ | ✅ | ✅ |

Dolap'ı tam otomatiğe taşımak için önerilen yollar:

1. **Dolap'a yazılı başvuru (öneri):** Butik satıcı destek hattına "Butik satıcılar için ürün/stok/sipariş API'si veya entegratör programı var mı?" diye sorun. Dolap, Trendyol grubunda; Trendyol'un resmî Partner API'si var.
2. **Zhoes'a yazılı soru:** "Dolap ile resmî bir iş ortaklığınız var mı? Dolap şifremi istiyor musunuz?" Cevap resmî ortaklık ve şifresiz yetkilendirme ise sisteme bir Zhoes bağlayıcısı yazılabilir. Ücretli olduğu için önce onayınız alınır.
3. **Paralel kanal:** Trendyol'u ikinci kanal olarak ekleyin. Resmî API'si olduğu için orada her şey tam otomatik olur ve aynı stok havuzunu paylaşır.

## 5. Teknoloji seçimleri ve gerekçeleri

| Katman | Seçim | Gerekçe |
|---|---|---|
| Backend | **Python 3.13 + FastAPI** | XML/CSV işleme (lxml) ve veri dönüşümünde güçlü. Otomatik OpenAPI dokümanı (`/api/docs`). Tip güvenli doğrulama (Pydantic). |
| Veritabanı | **PostgreSQL 16** | Stok rezervasyonunda satır kilidi (`FOR NO KEY UPDATE`), benzersizlik kısıtları ve advisory lock. Eş zamanlı satış güvenliği bunlara dayanıyor. |
| Zamanlanmış görevler | **Redis + Celery (worker + beat)** | Python ekosistemiyle aynı dil. Otomatik tekrar deneme (üstel bekleme) ve `acks_late` ile görev kaybı olmaz. |
| Panel | **Next.js 16 (React 19, TypeScript)** | Mobil uyumlu, Türkçe. API aynı kökenden vekillenir; çerez `SameSite=Strict` kalır, CORS gerekmez. |
| Güvenlik | Fernet şifreleme, bcrypt, JWT httpOnly çerez, 3 rol, işlem kaydı, giriş deneme sınırı | Ayrıntılar §7'de. |
| Barındırma | Docker Compose, tek sanal sunucu | Düşük maliyet. Büyüdüğünde servisler ayrı sunuculara taşınabilir. **Satın almadan önce onayınız alınacak** (§9). |

## 6. Otomasyon kuralları: nasıl karşılandı?

* **Tekrar yayın yok:** Her `(kanal, varyant)` için tek ilan (DB `UNIQUE`). Ürün model koduyla, varyant SKU ile eşleşir.
* **Stok rezervasyonu ve tutarlılık:** Sipariş gelince varyant satırı kilitlenir, rezervasyon yazılır ve **tüm kanalların** stoğu yeniden hesaplanır. Eş zamanlı iki sipariş son ürünü birlikte alamaz: biri başarılı olur, diğeri "fazla satış" olarak işaretlenir ve kritik uyarı üretir (test edildi).
* **Çift düşüm yok:** Kargolanan siparişin rezervasyonu, sonraki feed okumasında "tüketildi" sayılır. Böylece tedarikçi stoğu düştüğünde aynı satış ikinci kez düşülmez.
* **Zararına satış yok:** Başabaşın altındaki her fiyat (elle girilen dahil) engellenir. Satıştaki ilan otomatik olarak durdurulur.
* **Bozuk feed koruması:** Feed boş gelirse veya ürünlerin %50'sinden fazlası kaybolursa ürünler pasife alınmaz ve kritik uyarı verilir.
* **Hata yönetimi:** API'li kanallarda başarısız işlem sonraki turda yeniden denenir. Eşik aşılırsa ilan "hata" durumuna geçer ve bildirim gönderilir. Celery görevleri üstel beklemeyle 5 kez denenir. Çakışan çalışmalar PostgreSQL advisory lock ile engellenir.
* **Bildirim:** Hata, kritik ve uyarı seviyeleri Telegram veya webhook ile bildirilir. Acil Dolap görevi 120 dakikadan uzun bekletilirse ayrıca uyarı gelir.

## 7. Güvenlik

* Dolap şifreniz **hiçbir yerde istenmez ve saklanmaz.** Sistem Dolap'a hiçbir istek göndermez.
* E-Depo feed adresi (token içerebilir) **Fernet ile şifreli** saklanır ve panelde bir daha gösterilmez. Ana anahtar yalnızca sunucu ortam değişkenindedir.
* Parolalar bcrypt ile saklanır. Oturum httpOnly + SameSite=Strict çerezle tutulur. 15 dakikada 10 hatalı girişten sonra geçici kilit devreye girer.
* Roller: Yönetici / Operatör / İzleyici. Tüm yazma işlemleri denetim kaydına (audit log) yazılır.
* XML ayrıştırıcıda XXE ve ağ erişimi kapalıdır (test edildi). Keyfi dosya yolu ayarlanamaz.

## 8. Aşama 8: Test sonuçları

Testler gerçek PostgreSQL ve Redis üzerinde, **sentetik test verisiyle** çalıştırıldı (`backend/samples/`; gerçek ürün değildir).

* **Otomatik testler: 33/33 geçti** (`pytest`, eşzamanlılık testi 5 tekrarda kararlı).
  * Fiyat motoru (6): yuvarlama, komisyon/kargo, taban fiyat, zarar engeli, eksik alış fiyatı, minimum kâr.
  * Feed (5): iç içe XML, düz CSV, Türkçe sayı biçimleri, XXE, bozuk XML.
  * Akış (16): idempotent katalog, otomatik yayın ve güvenlik payı, başlık temizliği, Dolap görev döngüsü, acil kapatma ve gereksizleşen görevin kapanması, maliyet artışında fiyat güncelleme, zarar engelinde durdurma, rezervasyon ve kanallara yayma, iptal, kargo sonrası rezerv tüketimi, fazla satış, **eş zamanlı son ürün**, Sandbox sipariş çekme, Dolap sipariş API'sinin "desteklenmiyor" olarak raporlanması, feed anomalisi, kaldırılan ürün, API hatasında tekrar deneme.
  * API (6): kimlik doğrulama, giriş kilidi, rol yetkileri, uçtan uca panel akışı, şifreli erişim bilgisi, dosya yükleme.
* **Celery + Redis:** Katalog ve sağlık görevleri gerçek worker'da çalıştırıldı ve başarılı oldu.
* **Tarayıcı (Playwright) uçtan uca senaryo:** giriş → E-Depo bağlantı testi (2 ürün, 4 varyant) → senkronizasyon → Dolap fiyat kuralı → taslakları yayınla → işlem kuyruğunda 3 yayın görevi → ilan numaralarıyla onay → Dolap siparişi girildi → Sandbox siparişi çekildi. Sonuçta Dolap için acil "satışa kapat" ve "stok güncelle" görevleri, iki "E-Depo'ya ilet" görevi ve 2 stok uyuşmazlığı (manuel onay bekleyen) doğru oluştu. JavaScript hatası yok. Mobil görünüm kontrol edildi.

**Test edilemeyen:** Gerçek Moda Yakamoz feed'i (adres/örnek yok) ve gerçek Dolap hesabı (API yok; bilinçli olarak dokunulmadı).

## 9. Sizden gereken erişimler ve kararlar

| # | Gereken | Neden | Not |
|---|---|---|---|
| 1 | **E-Depo XML feed adresi** veya bir **örnek XML/CSV dışa aktarımı** | Alan eşlemesini gerçek veriyle doğrulamak | Panelde Kanal Yönetimi → E-Depo bölümüne girersiniz; şifreli saklanır. Bana sohbette göndermeyin. |
| 2 | Moda Yakamoz'a sorular: feed ne sıklıkla güncelleniyor, alış fiyatı feed'de var mı, **sipariş iletimi** nasıl (panel/API/e-posta)? | Güvenlik payı ve sipariş akışı | |
| 3 | Dolap hesap türünüz (bireysel / Butik) ve güncel **komisyon + hizmet bedeli + kargo** tutarları | Fiyat kuralı. Şu an %0 girili olduğu için panel uyarı veriyor. | |
| 4 | Dolap'a API sorusu (§4'teki metin) | Tam otomasyon imkânı | |
| 5 | **Sunucu onayı** (ücretli) | Canlıya alma | Öneri: 2 vCPU / 4 GB RAM bir sanal sunucu (aylık yaklaşık 5–10 €) + alan adı. Satın almadan önce onayınızı bekliyorum. |
| 6 | Telegram bot (ücretsiz, opsiyonel) | Acil bildirimler | |

## 10. Aşama durumu

| Aşama | Durum |
|---|---|
| 1. E-Depo incelemesi | ✅ (feed şeması gerçek örnekle doğrulanacak) |
| 2. Dolap araştırması | ✅ Resmî API yok; yarı otomatik model |
| 3. Bağlantı yöntemi | ✅ |
| 4. Veritabanı + backend | ✅ |
| 5. Ürün/stok/fiyat senkronizasyonu | ✅ |
| 6. Sipariş yönetimi | ✅ |
| 7. Yönetim paneli (10 bölüm + Dolap İşlem Kuyruğu) | ✅ |
| 8. Test ortamında test | ✅ (sentetik veri) |
| 9. Gerçek hesaba geçiş onayı | ⏸ **Onayınız ve §9'daki bilgiler bekleniyor** |
| 10. Canlıya alma ve izleme | ⏸ Hazır: Docker Compose, `/api/health` (uptime izleme), uyarı ve bildirim altyapısı |

## Kaynaklar

* [Moda Yakamoz: XML Bayilik & Stoksuz Satış](https://modayakamoz.com/xmlbayilik/)
* [Moda Yakamoz: Trendyol Entegrasyonu rehberi](https://modayakamoz.com/xmlbayilik/blog/trendyol-entegrasyonu/)
* [Moda Yakamoz: Kadın Giyim XML Bayilik](https://modayakamoz.com/xmlbayilik/blog/kadin-giyim-xml-bayilik/)
* [ShopPHP: Tedarikçi XML Entegrasyonu](https://www.shopphp.net/m/xml-entegrasyon)
* [Dolap Platform Kuralları (yardım merkezi)](https://dolap-help.freshdesk.com/support/solutions/articles/150000041501-dolap-platform-kurallar-)
* [Dolap: Satışı yasak ürünler](https://dolap-help.freshdesk.com/support/solutions/articles/150000041491-sat-%C5%9F-yasak-%C3%BCr%C3%BCnler-listesi)
* [Dolap'ta satış: Butik ve ticari satıcı (Wionsoft)](https://wionsoft.com/blog/dolap-uygulamasinda-satis-yapmak-taktikler)
* [Zhoes: Dolap ve Gardrops API](https://zhoes.com.tr/gelistiriciler)
* [GitHub etuncercom/dolap_flask (iç API; kullanılmadı)](https://github.com/etuncercom/dolap_flask)
* [Apify Dolap Listing Scraper](https://apify.com/tamgadev/dolap-listing-scraper/api/cli)
* [Trendyol geliştirici dokümanı](https://developers.trendyol.com/)
