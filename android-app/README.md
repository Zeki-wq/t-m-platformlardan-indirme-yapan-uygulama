# Chester Download Manager — Android

Uygulama içi **Chromium/WebView** tarayıcısı olan mobil indirme yöneticisi. Chrome eklentisi yoktur; tarayıcı uygulamanın kendisindedir.

## Bölümler

- **Ana sayfa:** indirme sayısı, motor durumu, bölümlere giriş.
- **Video:** link yapıştır, MP4/MP3 ve kalite seç, indir, iptal et.
- **Tarayıcı:** sekmeler, adres çubuğu, geri/ileri/yenile, medya algılama, indirme yakalama, çerez aktarma, masaüstü sitesi.
- **İndirilenler:** `Download/Crow` (ve eski `Download/Indirici`) dosyalarını listele, aç.
- **Ayarlar:** uygulama güncelleme kontrolü, yt-dlp güncelleme, depolama, ana sayfa, çerez kullanımı, varsayılan kalite.

## Gerekenler

- **JDK 17**
- **Android SDK** — platform 34, build-tools 34.0.0
- Gradle wrapper depoda hazır (`gradlew.bat`)

## Derleme

```bat
cd android-app
set JAVA_HOME=C:\path\to\jdk-17
set ANDROID_HOME=C:\path\to\android-sdk
gradlew.bat assembleRelease
```

APK: `app\build\outputs\apk\release\app-release.apk`

Hızlı deneme için:

```bat
gradlew.bat assembleDebug
```

## Notlar

- Paket kimliği `com.zeki.indirici` korunur; eski APK'nın üzerine güncelleme olarak kurulabilir.
- İmzalama için `app/indirici.keystore` kullanılır (mevcut proje anahtarı).
- İndirme motoru [youtubedl-android](https://github.com/yausername/youtubedl-android) üzerinden yt-dlp + Python + FFmpeg taşır. İlk açılışta motor hazırlanırken kısa bir bekleme olur.
- Tarayıcı, Android sistem WebView'ini kullanır (modern Android'de Chromium tabanlıdır). Ayrı bir Chromium APK'sı kurulmaz.
- Tarayıcıda giriş yapılan sitenin çerezleri menüden **Çerezleri indiriciye aktar** ile `files/cookies.txt` dosyasına yazılır; yt-dlp bu dosyayı kullanır.
- Doğrudan dosya indirmeleri Android `DownloadManager` ile `Download/Crow` klasörüne kaydedilir.
