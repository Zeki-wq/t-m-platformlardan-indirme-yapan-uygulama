# Chester Download Manager

**Windows masaüstü** ve **Android** için tam özellikli indirme yöneticisi: video ve müzik araması, yerleşik önizleme, segmentli dosya indirme, devam ettirme, Chrome eklentisi ve Android'de kendi Chromium tabanlı tarayıcısı. Linki yapıştır ya da arama yap; videoları **MP4**, müzikleri **MP3** (ve daha fazlası) olarak istediğin kalitede indir. Masaüstü sürümü tarayıcı sekmesi değil, kendi penceresinde açılan bir uygulamadır.

İndirme motoru [yt-dlp](https://github.com/yt-dlp/yt-dlp), dönüştürme için FFmpeg, doğrudan dosyalar için segmentli HTTP motoru kullanır. Her şey kendi cihazında çalışır; hiçbir veri sunucuya gitmez.

![Chester Download Manager ekran görüntüsü](docs/ekran-final.png)

## İndir

| Platform | Dosya | Not |
|---|---|---|
| **Windows** | `ChesterDownloadManager-Setup-<sürüm>.exe` | Kurulum sihirbazı (yönetici gerekmez) |
| **Android** | `ChesterDownloadManager-<sürüm>.apk` | İmzalı release APK (GitHub Actions ile üretilir) |

İndirme bağlantıları deponun **Releases** bölümünde: <https://github.com/Zeki-wq/t-m-platformlardan-indirme-yapan-uygulama/releases>

- **Windows:** Setup dosyasını çalıştır → İleri → Kur. Masaüstü ve Başlat menüsüne kısayol eklenir.
- **Android (eski sürüm):** APK'yı telefona indir → aç → “Bilinmeyen kaynaklara izin ver” → Kur.

## Özellikler

- **Ana sayfa + bölümler:** Video & müzik, indirme yöneticisi ve Chrome eklentisi panelleri arasında geçiş.
- **Link yapıştır** → video bilgileri gelir, kalite ve format seçip indirirsin.
- **Yerleşik oynatıcı:** sonuç kartına veya bağlantıya tıklayınca video/ses önizlemesi açılır (video için ilk 60 saniye, ses için tamamı).
- **Arama yaz** → sonuçlar kapak görseliyle listelenir, tek tıkla indirilir.
- **Bağlantıdan indir:** ZIP, PDF, EXE, ISO gibi doğrudan dosyalar için segmentli HTTP motoru; 4–16 bağlantı, hız/kalan süre, `Range` desteği ve tek akışa otomatik düşme.
- **Devam ettirme:** yarıda kalan dosya `.indirici.part` + `.indirici.json` ile korunur; aynı bağlantıyı tekrar başlatınca veya **Devam ettir**'e basınca kaldığı yerden sürer. ETag / Last-Modified değişmişse baştan indirir.
- **Chrome eklentisi:** bağlantıya sağ tık → **Chester ile indir**; bağlantı yönetici panelinde hazır açılır.
- **Güncelleme kontrolü:** Masaüstünde kenar çubuğundaki güncelleme bildirimi veya **Ayarlar → Güncellemeyi kontrol et**; Android'de **Ayarlar → Uygulama güncellemesi** bölümü GitHub'daki son sürümü denetler.
- **Video:** MP4, MKV, WEBM — kaynağın sunduğu tüm çözünürlükler (144p'den 4K/8K'ya).
- **Ses:** MP3, M4A, OPUS, WAV, FLAC — 128 / 192 / 256 / 320 kbps veya "en iyi".
- **Oynatma listesi:** liste linkinde "tüm listeyi indir" seçeneği.
- İndirme kuyruğu, canlı ilerleme, hız / kalan süre, iptal etme.
- **Ayarlar ekranı:** tarayıcı çerezleri veya `cookies.txt` ile giriş gerektiren siteler.
- **Android (yeni mobil sürüm):** ana sayfa, **Video & Müzik**, **Tarayıcı**, **İndirilenler** ve **Ayarlar** bölümleri; alt menüyle geçiş.
- **Android tarayıcısı:** uygulamanın içinde Chromium/WebView tabanlı, sekmeli tarayıcı. Sayfadaki `<video>` / `<audio>` / medya bağlantılarını algılar, tek dokunuşla indiriciye gönderir; doğrudan dosya indirmelerini yakalar. Ayrı bir Chromium APK'sı gerekmez.
- **Android çerez köprüsü:** tarayıcıda giriş yaptığın sitenin çerezlerini yt-dlp biçimine aktarır (Instagram/TikTok gibi giriş isteyen siteler için).
- **Android (eski sürüm):** Instagram/TikTok'ta “Paylaş → İndirici” ile linki doğrudan uygulamaya gönder.
- 1000+ site: YouTube, Instagram, TikTok, X (Twitter), SoundCloud, Vimeo, Facebook, Dailymotion…

## Instagram / TikTok / Facebook çalışmıyor mu?

Bu siteler çoğu zaman **giriş (çerez)** ister. Uygulamada bunun için ayar ekranı var:

1. Uygulamayı aç → **Ayarlar** → **Giriş gerektiren siteler**.
2. **Tarayıcı** listesinden giriş yaptığın tarayıcıyı seç (Chrome, Edge, Firefox…).
   - Tarayıcı açıkken giriş dosyası kilitli olabilir. **Girişi dene** hata verirse tarayıcıyı tamamen kapatıp tekrar dene.
3. Ya da **Kayıt seçenekleri** altından `cookies.txt` dosyasının yolunu göster:
   - Chrome/Edge için **“Get cookies.txt LOCALLY”** uzantısını kur, `instagram.com` sayfasında dışa aktar, dosya yolunu yaz.
4. **Kaydet** → **Girişi dene**. “Çerezler okundu: N adet” yazarsa hazır.

Masaüstünde `ayarlar.json` dosyasını elle de düzenleyebilirsin:

```json
{
  "cookies_from_browser": "chrome",
  "cookies_file": ""
}
```

Android'de uygulama, giriş gerektiren siteler için kendi içindeki video indiriciyi otomatik günceller. Yine sorun olursa **Ayarlar → Video indirici → İndiriciyi güncelle** düğmesine bas.

## Windows — Python ile çalıştırma

1. Python 3.10 veya üzeri: <https://www.python.org/downloads/>
   Kurulum ekranında **“Add python.exe to PATH”** kutusunu işaretle.
2. **`baslat.bat`** dosyasına çift tıkla.

İlk çalıştırmada paketler otomatik kurulur (birkaç dakika), ardından uygulama kendi penceresinde açılır. FFmpeg ayrıca kurmana gerek yok; `imageio-ffmpeg` ile birlikte gelir.

Windows 10/11'de **WebView2** genelde hazırdır. Değilse: <https://developer.microsoft.com/microsoft-edge/webview2/>

## Chrome eklentisi

Uygulamanın içindeki **Chrome Eklentisi** bölümü kurulum adımlarını gösterir. Elle kurmak için:

1. Uygulamada **Chrome Eklentisi → Eklenti klasörünü aç** düğmesine bas (veya projedeki `chrome-eklenti` klasörünü aç).
2. Chrome'da `chrome://extensions` adresine git.
3. Sağ üstteki **Geliştirici modu**'nu aç.
4. **Paketlenmemiş öğe yükle** → `chrome-eklenti` klasörünü seç.
5. Bir bağlantıya sağ tıkla → **Chester ile indir**. Bağlantı uygulamanın indirme yöneticisinde hazır açılır.

Eklenti popup'ındaki **Ayarlar**'dan uygulama adresini değiştirebilirsin (varsayılan `http://127.0.0.1:8765`). Eklenti yalnızca yerel uygulamaya bağlanır; indirme kendiliğinden başlamaz, önce panelde onaylarsın.

## Windows — EXE / kurulum dosyası derleme

```bat
derle.bat
```

Bu betik sırayla:

1. `dist\ChesterDownloadManager\ChesterDownloadManager.exe` üretir (PyInstaller, birkaç dakika).
2. Inno Setup kuruluysa `kurulum\ChesterDownloadManager-Setup-1.6.0.exe` dosyasını oluşturur.

Sadece Inno Setup ile kurulum dosyası üretmek için:

```bat
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" kurulum.iss
```

Kurulum **kullanıcı bazlıdır** (yönetici izni istemez), `%LOCALAPPDATA%\Programs\Chester Download Manager` klasörüne kurulur. İndirilen dosyalar `%USERPROFILE%\Downloads\Chester Download Manager` klasörüne gider.

## Android — APK derleme

Android uygulaması ayrı bir native projedir. Kaynak `android-app/` klasöründe; depoda ayrıca eski sürümün hazır APK'sı `apk/` altında durur.

Yeni mobil sürüm **Chester Download Manager** adını taşır ve şu bölümleri içerir:

| Bölüm | İşlev |
|---|---|
| **Ana sayfa** | İndirme sayısı, motor durumu ve bölümlere hızlı giriş |
| **Video** | Link yapıştır, MP4/MP3 ve kalite seç, indir; kuyruk ve iptal |
| **Tarayıcı** | Chromium/WebView tabanlı sekmeli tarayıcı, medya algılama, indirme yakalama, çerez aktarma |
| **İndirilenler** | `Download/Crow` klasöründeki dosyaları listele, aç, klasörü aç |
| **Ayarlar** | Uygulama güncelleme kontrolü, video indiriciyi güncelleme, indirme klasörü, tarayıcı ana sayfası, giriş bilgileri, varsayılan kalite |

Chrome eklentisi mobil sürümde **yoktur**; tarayıcı uygulamanın içindedir. Paket kimliği `com.zeki.indirici` korunur, böylece eski APK'nın üzerine güncelleme olarak kurulabilir.

Gerekenler: **JDK 17** ve **Android SDK** (platform 34, build-tools 34.0.0). Gradle wrapper depoda hazır.

```bat
cd android-app
set JAVA_HOME=C:\path\to\jdk-17
set ANDROID_HOME=C:\path\to\android-sdk
gradlew.bat assembleRelease
```

APK çıktısı: `app\build\outputs\apk\release\app-release.apk`

Telefona kurmak için APK'yı aç → “Bilinmeyen kaynaklara izin ver” → Kur. Uygulama [youtubedl-android](https://github.com/yausername/youtubedl-android) kütüphanesini kullanır (yt-dlp + Python + FFmpeg'i APK içinde taşır); ilk açılışta motor hazırlanırken kısa bir bekleme olur.

> Bu makinede Android SDK yoksa yalnızca kod tamamlanır; APK üretmek için yukarıdaki JDK 17 + SDK kurulumu gerekir.

## Kullanım

### Windows

1. Kutucuğa video linkini yapıştır (`https://...`) ve **Getir**'e bas; ya da aramak istediğin şeyi yazıp **Ara**'ya bas.
2. Açılan pencerede **Video (MP4)** veya **Müzik (MP3)** sekmesini seç.
3. Kaliteyi ve dosya formatını seç, **İndirmeyi başlat**'a bas.
4. İlerlemeyi **İndirmeler** bölümünden takip et.

### Android

1. Alt menüden **Video**'ya geç, linki yapıştır ve mod/kalite seçip **İndir**'e bas.
2. **Tarayıcı**'da gezin; sayfada medya bulunursa alttaki çubuktan **İndiriciye gönder** veya **Bağlantıyı indir**'e bas.
3. Giriş gerektiren sitelerde tarayıcıda oturum aç, menüden **Çerezleri indiriciye aktar**'ı seç; ardından videoyu indir.
4. İndirilen dosyalar **İndirilenler** bölümünde ve `Download/Crow` klasöründe görünür.

> İpucu: `youtube.com/watch?v=...` gibi başındaki `https://` eksik linkler otomatik tamamlanır.

## Kalite ve formatlar

| Tür | Formatlar | Kalite |
|---|---|---|
| Video | MP4, MKV, WEBM | Kaynağın sunduğu tüm çözünürlükler (144p – 8K) |
| Ses | MP3, M4A, OPUS, WAV, FLAC | 128, 192, 256, 320 kbps veya en iyi |

## Proje yapısı

```
desktop.py          Masaüstü giriş noktası (pywebview penceresi)
app.py              Sunucu + medya indirme akışı (Flask + yt-dlp)
downloader.py       Segmentli HTTP indirme motoru (.part + resume)
chrome-eklenti/     Chrome MV3 eklentisi (sağ tık → Chester ile indir)
static/
  index.html        Arayüz (ana sayfa + bölüm panelleri)
  style.css         Stiller
  app.js            Arayüz mantığı
assets/             Uygulama simgesi
docs/               Ekran görüntüleri
apk/                Derlenmiş Android APK
android-app/        Android uygulamasının kaynak kodu (Java + Gradle)
kurulum.iss         Inno Setup kurulum betiği
ayarlar.json        Ayarlar (çerez kullanımı için)
requirements.txt    Python paketleri
baslat.bat          Uygulamayı başlatır
derle.bat           EXE + kurulum dosyası derler
```

Mimari: `desktop.py`, Flask sunucusunu arka planda başlatır ve arayüzü pywebview (Edge WebView2) penceresinde gösterir. Tarayıcı arayüzüyle aynı kod kullanılır; `python app.py` ile tarayıcı modunda da açılabilir.

## Sorun giderme

**Pencere açılmıyor / uygulama başlamıyor**
Proje klasöründeki `crow-hata.log` dosyasına bak. Genelde sebep eksik paket veya WebView2'dir. `baslat.bat` paketleri kurar; WebView2 için yukarıdaki bağlantıyı kullan.

**“Sign in to confirm you're not a bot” / bot kontrolü**
YouTube bazen IP'yi doğrulama ister. **⚙ Ayarlar**'dan tarayıcı çerezlerini seç (tarayıcın kapalı olsun) ve tekrar dene.

**Instagram “empty media response” / “login required”**
Gönderi herkese açık değil ya da giriş istiyor. **⚙ Ayarlar**'dan çerez ekle. Ayrıca linkin doğru olduğundan emin ol (`instagram.com/reel/...`).

**TikTok “IP address is blocked”**
TikTok bazı ağları/IP'leri engelliyor. Mobil veri veya farklı bir ağ dene.

**MP3 indirirken “Bu videoda ses parçası yok”**
Bazı Instagram reels'leri sessizdir (kaynakta hiç ses akışı yoktur). Aynı linki **Video (MP4)** olarak indirebilirsin; MP3'e dönüştürülecek ses bulunmadığı için uygulama bunu baştan söyler.

**Bir site aniden çalışmıyorsa**
Siteler sık değişir; yt-dlp'yi güncellemek genelde çözer. Python sürümünde sayfanın altındaki **“yt-dlp'yi güncelle”**, Android'de **“yt-dlp'yi güncelle”** düğmesini kullan.

**“FFmpeg yok” uyarısı**
`baslat.bat` paketleri kurunca FFmpeg hazır olur. Değilse:

```bat
python -m pip install --upgrade imageio-ffmpeg
```

**İndirme yarıda kalıyor**
Uygulama penceresi kapanınca indirme durur. Pencereyi açık bırak. Video/ses indirmelerinde aynı dosyayı tekrar başlatırsan kaldığı yerden devam eder. Dosya indirmelerinde **Durdur** → **Devam ettir** kullanabilirsin; `.indirici.part` ve `.indirici.json` dosyaları tamamlanana kadar korunur.

**Farklı port kullanmak**

```bat
set PORT=9000
python desktop.py
```

## GitHub

Depo: <https://github.com/Zeki-wq/t-m-platformlardan-indirme-yapan-uygulama>

```bat
git clone https://github.com/Zeki-wq/t-m-platformlardan-indirme-yapan-uygulama.git
cd t-m-platformlardan-indirme-yapan-uygulama
baslat.bat
```

## Notlar

- Masaüstü uygulaması yalnızca `127.0.0.1` üzerinde dinler; ağdaki başka cihazlar erişemez.
- İndirme geçmişi yalnızca bellekte tutulur; uygulamayı kapatınca sıfırlanır (dosyalar kalır).
- Android (eski sürüm) dosyaları `Download/Indirici` klasörüne kaydedilir; yeni mobil sürüm `Download/Crow` klasörünü kullanır ve eski klasörü de listeler.
- Bu araç yalnızca **hakkına sahip olduğun** veya indirmeye izin verilen içerikler için kullanılmalıdır. İndirdiğin içeriklerin telif haklarına ve sitelerin kullanım koşullarına saygı göster.
