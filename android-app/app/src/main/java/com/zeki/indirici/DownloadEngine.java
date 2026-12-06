package com.zeki.indirici;

import android.content.ContentValues;
import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.text.TextUtils;
import android.util.Log;
import android.webkit.MimeTypeMap;

import com.yausername.ffmpeg.FFmpeg;
import com.yausername.youtubedl_android.YoutubeDL;
import com.yausername.youtubedl_android.YoutubeDLRequest;
import com.yausername.youtubedl_android.YoutubeDLResponse;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

import kotlin.Unit;

/**
 * yt-dlp + FFmpeg motorunu tek yerde toplar. Video bölümü ve tarayıcı aynı
 * motoru kullanır; indirme durumu aktivite yeniden oluşturulsa bile korunur.
 */
public final class DownloadEngine {

    private static final String TAG = "CrowEngine";
    private static final String PROCESS_ID = "crow-download";
    private static final String PREFS = "crow";
    private static final String FOLDER = "Crow";

    public interface InitCallback {
        void onResult(String error);
    }

    public interface ProgressCallback {
        void onProgress(int percent, String text);
    }

    public interface FinishCallback {
        void onFinish(List<String> savedFiles, String error);
    }

    public interface UpdateCallback {
        void onResult(String message);
    }

    private static volatile DownloadEngine instance;

    public static DownloadEngine get(Context context) {
        if (instance == null) {
            synchronized (DownloadEngine.class) {
                if (instance == null) {
                    instance = new DownloadEngine(context.getApplicationContext());
                }
            }
        }
        return instance;
    }

    private final Context appContext;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Object initLock = new Object();
    private final List<InitCallback> initCallbacks = new ArrayList<>();

    private volatile boolean initialized = false;
    private volatile boolean initializing = false;
    private volatile boolean downloading = false;

    private DownloadEngine(Context context) {
        this.appContext = context;
    }

    public boolean isReady() {
        return initialized;
    }

    public boolean isDownloading() {
        return downloading;
    }

    public void init(InitCallback callback) {
        if (initialized) {
            if (callback != null) {
                post(() -> callback.onResult(null));
            }
            return;
        }
        synchronized (initLock) {
            if (callback != null) {
                initCallbacks.add(callback);
            }
            if (initializing) {
                return;
            }
            initializing = true;
        }

        new Thread(() -> {
            String error = null;
            try {
                YoutubeDL.getInstance().init(appContext);
                FFmpeg.getInstance().init(appContext);
            } catch (Throwable t) {
                Log.e(TAG, "motor başlatılamadı", t);
                error = friendly(t);
            }

            final String initError = error;
            synchronized (initLock) {
                initialized = initError == null;
                initializing = false;
                for (InitCallback cb : initCallbacks) {
                    post(() -> cb.onResult(initError));
                }
                initCallbacks.clear();
            }

            if (initError == null) {
                autoUpdateOnce();
            }
        }, "crow-init").start();
    }

    /** İlk kurulumda yt-dlp'yi bir kez günceller (Instagram/TikTok için önemli). */
    private void autoUpdateOnce() {
        SharedPreferences prefs = prefs();
        if (prefs.getBoolean("ytdlp_updated", false)) {
            return;
        }
        try {
            YoutubeDL.getInstance().updateYoutubeDL(
                    appContext, YoutubeDL.UpdateChannel._STABLE);
            prefs.edit().putBoolean("ytdlp_updated", true).apply();
        } catch (Throwable t) {
            Log.w(TAG, "otomatik yt-dlp güncellemesi başarısız", t);
        }
    }

    public String version() {
        try {
            return YoutubeDL.getInstance().version(appContext);
        } catch (Throwable t) {
            return null;
        }
    }

    public boolean download(String url, boolean audio, String quality,
                            ProgressCallback progress, FinishCallback finish) {
        return download(url, audio, quality, null, null, null, null, progress, finish);
    }

    public boolean download(String url, boolean audio, String quality,
                            String referer, String origin, String userAgent, String customTitle,
                            ProgressCallback progress, FinishCallback finish) {
        if (!initialized || downloading) {
            return false;
        }
        downloading = true;

        File base = appContext.getExternalFilesDir(null);
        if (base == null) {
            base = appContext.getFilesDir();
        }
        final File work = new File(base, "is");
        if (!work.exists() && !work.mkdirs()) {
            downloading = false;
            if (finish != null) {
                post(() -> finish.onFinish(new ArrayList<>(), "Geçici klasör oluşturulamadı."));
            }
            return false;
        }

        final Set<String> before = new HashSet<>(Arrays.asList(names(work)));
        final long startedAt = System.currentTimeMillis();

        new Thread(() -> {
            String error = null;
            List<String> saved = new ArrayList<>();
            try {
                YoutubeDLRequest request = buildRequest(
                        url, audio, quality, referer, origin, userAgent, customTitle, work);
                YoutubeDLResponse response = YoutubeDL.getInstance().execute(
                        request, PROCESS_ID, (value, eta, line) -> {
                            final int percent = value == null
                                    ? 0 : Math.max(0, Math.min(100, Math.round(value)));
                            final String text = line == null ? "" : line.trim();
                            if (progress != null) {
                                post(() -> progress.onProgress(percent, text));
                            }
                            return Unit.INSTANCE;
                        });
                Log.i(TAG, "exit=" + response.getExitCode());
                saved = publishNew(work, before, startedAt);
            } catch (Throwable t) {
                Log.e(TAG, "indirme hatası", t);
                error = friendly(t);
            }

            downloading = false;
            final String err = error;
            final List<String> files = saved;
            if (finish != null) {
                post(() -> finish.onFinish(files, err));
            }
        }, "crow-download").start();
        return true;
    }

    public void cancel() {
        try {
            YoutubeDL.getInstance().destroyProcessById(PROCESS_ID);
        } catch (Throwable t) {
            Log.w(TAG, "iptal edilemedi", t);
        }
    }

    public void update(UpdateCallback callback) {
        if (downloading) {
            if (callback != null) {
                post(() -> callback.onResult("Önce devam eden indirmeyi bitir."));
            }
            return;
        }
        new Thread(() -> {
            String message;
            try {
                YoutubeDL.getInstance().updateYoutubeDL(
                        appContext, YoutubeDL.UpdateChannel._STABLE);
                message = "Motor güncellendi.";
            } catch (Throwable t) {
                Log.e(TAG, "yt-dlp güncellenemedi", t);
                message = "Güncelleme başarısız: " + friendly(t);
            }
            final String text = message;
            if (callback != null) {
                post(() -> callback.onResult(text));
            }
        }, "crow-update").start();
    }

    private SharedPreferences prefs() {
        return appContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private YoutubeDLRequest buildRequest(String url, boolean audio, String quality,
                                          String referer, String origin, String userAgent,
                                          String customTitle, File work) {
        YoutubeDLRequest request = new YoutubeDLRequest(url);
        request.addOption("--no-mtime");
        request.addOption("--concurrent-fragments", 4);
        request.addOption("--retries", 5);

        String lowerUrl = url == null ? "" : url.toLowerCase(Locale.ROOT);
        String outTemplate = "%(title).80B [%(id)s].%(ext)s";
        if (!TextUtils.isEmpty(customTitle)
                && (lowerUrl.contains(".m3u8") || lowerUrl.contains(".mpd"))) {
            String clean = sanitizeFilename(customTitle);
            if (!clean.isEmpty()) {
                String tag = Long.toHexString(System.currentTimeMillis() & 0xFFFFFFL);
                outTemplate = clean + " [" + tag + "].%(ext)s";
            }
        }
        request.addOption("-o", new File(work, outTemplate).getAbsolutePath());

        if (!TextUtils.isEmpty(referer)) {
            request.addOption("--referer", referer);
        }
        if (!TextUtils.isEmpty(origin)) {
            request.addOption("--add-header", "Origin:" + origin);
        }
        if (!TextUtils.isEmpty(userAgent)) {
            request.addOption("--user-agent", userAgent);
        }

        SharedPreferences prefs = prefs();
        if (prefs.getBoolean("use_browser_cookies", true)) {
            File cookies = new File(appContext.getFilesDir(), "cookies.txt");
            if (cookies.isFile() && cookies.length() > 0) {
                request.addOption("--cookies", cookies.getAbsolutePath());
            }
        }

        if (audio) {
            int kbps = digits(quality);
            if (kbps <= 0) {
                kbps = 192;
            }
            request.addOption("-x");
            request.addOption("--audio-format", "mp3");
            request.addOption("--audio-quality", kbps + "K");
            request.addOption("--embed-metadata");
        } else {
            String selector;
            int height = digits(quality);
            if (height <= 0) {
                selector = "bv*+ba/b";
            } else {
                selector = "bv*[height<=" + height + "]+ba/b[height<=" + height + "]/b";
            }
            request.addOption("-f", selector);
            request.addOption("--merge-output-format", "mp4");
        }
        return request;
    }

    private static String sanitizeFilename(String raw) {
        if (raw == null) {
            return "";
        }
        String cleaned = raw.replaceAll("[\\\\/:*?\"<>|\\r\\n\\t]+", " ")
                .replaceAll("\\s+", " ")
                .trim();
        if (cleaned.length() > 72) {
            cleaned = cleaned.substring(0, 72).trim();
        }
        return cleaned;
    }

    public static int digits(String value) {
        if (value == null) {
            return 0;
        }
        String only = value.replaceAll("[^0-9]", "");
        if (only.isEmpty()) {
            return 0;
        }
        try {
            return Integer.parseInt(only);
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private static String[] names(File dir) {
        String[] result = dir.list();
        return result == null ? new String[0] : result;
    }

    private List<String> publishNew(File work, Set<String> before, long startedAt) {
        List<String> published = new ArrayList<>();
        File[] files = work.listFiles();
        if (files == null) {
            return published;
        }
        Arrays.sort(files, Comparator.comparingLong(File::lastModified));
        for (File file : files) {
            if (!file.isFile()) {
                continue;
            }
            String name = file.getName();
            if (name.endsWith(".part") || name.endsWith(".ytdl") || name.endsWith(".temp")) {
                continue;
            }
            boolean isNew = !before.contains(name) || file.lastModified() >= startedAt - 3000;
            if (!isNew) {
                continue;
            }
            try {
                published.add(publish(file));
                if (!file.delete()) {
                    Log.w(TAG, "geçici dosya silinemedi: " + name);
                }
            } catch (Throwable e) {
                Log.e(TAG, "kaydetme hatası", e);
                published.add(file.getAbsolutePath());
            }
        }
        return published;
    }

    /** Geçici dosyayı Download/Crow klasörüne taşır. */
    private String publish(File file) throws IOException {
        String name = file.getName();
        int dot = name.lastIndexOf('.');
        String ext = dot >= 0 ? name.substring(dot + 1).toLowerCase(Locale.ROOT) : "";
        String mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
        if (mime == null) {
            mime = "audio".equals(ext) || "mp3".equals(ext)
                    ? "audio/mpeg" : "application/octet-stream";
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ContentValues values = new ContentValues();
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
            values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
            values.put(MediaStore.MediaColumns.RELATIVE_PATH,
                    Environment.DIRECTORY_DOWNLOADS + "/" + FOLDER);
            values.put(MediaStore.MediaColumns.IS_PENDING, 1);

            Uri uri = appContext.getContentResolver()
                    .insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
            if (uri == null) {
                throw new IOException("MediaStore kaydı açılamadı");
            }
            try (InputStream in = new FileInputStream(file);
                 OutputStream out = appContext.getContentResolver().openOutputStream(uri)) {
                if (out == null) {
                    throw new IOException("Çıkış akışı açılamadı");
                }
                copy(in, out);
            }
            ContentValues done = new ContentValues();
            done.put(MediaStore.MediaColumns.IS_PENDING, 0);
            appContext.getContentResolver().update(uri, done, null, null);
            return "Download/" + FOLDER + "/" + name;
        }

        File dir = folder();
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IOException("İndirilenler klasörü oluşturulamadı");
        }
        File target = new File(dir, name);
        try (InputStream in = new FileInputStream(file);
             OutputStream out = new FileOutputStream(target)) {
            copy(in, out);
        }
        return target.getAbsolutePath();
    }

    private static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] buffer = new byte[16384];
        int read;
        while ((read = in.read(buffer)) > 0) {
            out.write(buffer, 0, read);
        }
        out.flush();
    }

    public static File folder() {
        return new File(
                Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
                FOLDER);
    }

    public static String friendly(Throwable throwable) {
        String message = throwable.getMessage();
        if (TextUtils.isEmpty(message)) {
            message = throwable.toString();
        }
        String clean = message.replaceAll("\u001B\\[[0-9;]*m", "").trim();
        String low = clean.toLowerCase(Locale.ROOT);

        if (low.contains("cloudflare") || low.contains("anti-bot") || low.contains("impersonate")) {
            return "Bu site anti-bot koruması kullanıyor. Videoyu Crow Tarayıcı'da açıp oynatarak yakalanan doğrudan akışı (.m3u8/.mp4) indirmeyi dene.";
        }
        if (low.contains("unsupported url")) {
            return "Bu site veya link desteklenmiyor.";
        }
        if (low.contains("canceled") || low.contains("cancelled")) {
            return "İndirme iptal edildi.";
        }
        if (low.contains("login") || low.contains("cookies") || low.contains("sign in")) {
            return "Bu içerik giriş gerektiriyor (özel ya da yaş kısıtlı). Tarayıcıda giriş yapıp çerezleri aktarmayı dene.";
        }
        if (low.contains("unable to obtain file audio codec") || low.contains("no audio")) {
            return "Bu videoda ses parçası yok (bazı Instagram reels'leri sessizdir). Videoyu MP4 olarak indirebilirsin.";
        }
        if (low.contains("private")) {
            return "İçerik gizli olduğu için indirilemiyor.";
        }
        if (low.contains("unavailable") || low.contains("not available") || low.contains("removed")) {
            return "İçerik kullanılamıyor (kaldırılmış veya bölgene kapalı olabilir).";
        }
        if (low.contains("timed out") || low.contains("timeout")) {
            return "Bağlantı zaman aşımına uğradı. Tekrar dene.";
        }
        if (low.contains("unable to resolve host") || low.contains("network")
                || low.contains("connection")) {
            return "İnternet bağlantısı kurulamadı. Bağlantını kontrol et.";
        }
        if (low.contains("no space")) {
            return "Cihazda yeterli alan yok.";
        }

        for (String line : clean.split("\n")) {
            if (line.startsWith("ERROR:")) {
                clean = line.substring(6).trim();
                break;
            }
        }
        return shorten(clean, 300);
    }

    public static String shorten(String value, int max) {
        if (value == null) {
            return "";
        }
        if (value.length() <= max) {
            return value;
        }
        return value.substring(0, max - 1) + "…";
    }

    private void post(Runnable runnable) {
        main.post(runnable);
    }
}
