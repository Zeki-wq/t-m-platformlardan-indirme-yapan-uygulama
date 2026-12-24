package com.zeki.indirici;

import android.content.Context;
import android.content.pm.PackageInfo;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** GitHub Releases ve etiketlerine göre uygulama güncellemesini kontrol eder. */
public final class UpdateChecker {

    public static final String REPO_URL =
            "https://github.com/Zeki-wq/t-m-platformlardan-indirme-yapan-uygulama";

    private static final String API_ROOT =
            "https://api.github.com/repos/Zeki-wq/t-m-platformlardan-indirme-yapan-uygulama";
    private static final Pattern VERSION_PATTERN =
            Pattern.compile("(\\d+(?:\\.\\d+){1,3})");
    private static final long CACHE_MS = 10 * 60 * 1000L;

    private static Result cached;
    private static long cachedAt;

    private UpdateChecker() {
    }

    public static final class Result {
        public final String current;
        public final String latest;
        public final boolean hasUpdate;
        public final String url;
        public final String notes;
        public final String error;

        Result(String current, String latest, boolean hasUpdate,
               String url, String notes, String error) {
            this.current = current;
            this.latest = latest;
            this.hasUpdate = hasUpdate;
            this.url = url;
            this.notes = notes;
            this.error = error;
        }
    }

    private static final class Candidate {
        int[] version;
        String tag;
        String url;
        String notes;
    }

    public static synchronized Result cachedResult() {
        if (cached != null && System.currentTimeMillis() - cachedAt < CACHE_MS) {
            return cached;
        }
        return null;
    }

    public static String currentVersion(Context context) {
        try {
            PackageInfo info = context.getPackageManager()
                    .getPackageInfo(context.getPackageName(), 0);
            if (info.versionName != null && !info.versionName.trim().isEmpty()) {
                return info.versionName.trim();
            }
        } catch (Exception ignored) {
            // yoksay
        }
        return "1.6.0";
    }

    public static Result check(Context context, boolean force) {
        if (!force) {
            Result hit = cachedResult();
            if (hit != null) {
                return hit;
            }
        }
        final String currentText = currentVersion(context);
        try {
            Result fresh = fetch(currentText);
            synchronized (UpdateChecker.class) {
                cached = fresh;
                cachedAt = System.currentTimeMillis();
            }
            return fresh;
        } catch (Exception exc) {
            Result fallback = cachedResult();
            if (fallback != null) {
                return fallback;
            }
            String message = exc.getMessage();
            if (message == null || message.trim().isEmpty()) {
                message = "bağlantı hatası";
            }
            return new Result(currentText, "", false, REPO_URL, "",
                    "Güncelleme kontrol edilemedi: " + message);
        }
    }

    private static Result fetch(String currentText) throws Exception {
        JSONArray releases = null;
        JSONArray tags = null;
        String lastError = null;

        try {
            releases = new JSONArray(get(API_ROOT + "/releases?per_page=20"));
        } catch (Exception exc) {
            lastError = exc.getMessage();
        }
        try {
            tags = new JSONArray(get(API_ROOT + "/tags?per_page=100"));
        } catch (Exception exc) {
            lastError = exc.getMessage();
        }
        if (releases == null && tags == null) {
            throw new Exception(lastError != null ? lastError : "GitHub'a ulaşılamadı");
        }

        Map<String, Candidate> allCandidates = new TreeMap<>();
        Map<String, Candidate> androidCandidates = new TreeMap<>();

        if (releases != null) {
            for (int i = 0; i < releases.length(); i++) {
                JSONObject release = releases.optJSONObject(i);
                if (release == null || release.optBoolean("draft", false)
                        || release.optBoolean("prerelease", false)) {
                    continue;
                }
                String tag = release.optString("tag_name", "").trim();
                int[] version = parseVersion(tag);
                if (version == null) {
                    continue;
                }
                String htmlUrl = release.optString("html_url", "");
                String apkUrl = "";
                JSONArray assets = release.optJSONArray("assets");
                if (assets != null) {
                    for (int a = 0; a < assets.length(); a++) {
                        JSONObject asset = assets.optJSONObject(a);
                        if (asset == null) {
                            continue;
                        }
                        String assetUrl = asset.optString("browser_download_url", "");
                        if (!assetUrl.isEmpty() && assetUrl.toLowerCase().endsWith(".apk")) {
                            apkUrl = assetUrl;
                            break;
                        }
                    }
                }
                boolean isAndroid = !apkUrl.isEmpty()
                        || tag.toLowerCase(java.util.Locale.ROOT).startsWith("android-");
                String url = !apkUrl.isEmpty()
                        ? apkUrl
                        : (!htmlUrl.isEmpty() ? htmlUrl : REPO_URL + "/releases");
                Candidate candidate = new Candidate();
                candidate.version = version;
                candidate.tag = tag;
                candidate.url = url;
                candidate.notes = release.optString("body", "");
                if (candidate.notes.length() > 1500) {
                    candidate.notes = candidate.notes.substring(0, 1500);
                }
                allCandidates.put(versionKey(version), candidate);
                if (isAndroid) {
                    androidCandidates.put(versionKey(version), candidate);
                }
            }
        }

        if (tags != null) {
            for (int i = 0; i < tags.length(); i++) {
                JSONObject tagObj = tags.optJSONObject(i);
                if (tagObj == null) {
                    continue;
                }
                String name = tagObj.optString("name", "").trim();
                int[] version = parseVersion(name);
                if (version == null) {
                    continue;
                }
                String key = versionKey(version);
                boolean isAndroid = name.toLowerCase(java.util.Locale.ROOT).startsWith("android-");
                if (!isAndroid && allCandidates.containsKey(key)) {
                    continue;
                }
                if (isAndroid && androidCandidates.containsKey(key)) {
                    continue;
                }
                Candidate candidate = new Candidate();
                candidate.version = version;
                candidate.tag = name;
                candidate.url = REPO_URL + "/releases";
                candidate.notes = "";
                if (!allCandidates.containsKey(key)) {
                    allCandidates.put(key, candidate);
                }
                if (isAndroid) {
                    androidCandidates.put(key, candidate);
                }
            }
        }

        if (allCandidates.isEmpty()) {
            throw new Exception("Sürüm bilgisi bulunamadı");
        }

        // Mobil uygulama öncelikle Android (APK içeren) sürümlerini karşılaştırır.
        Map<String, Candidate> candidates = !androidCandidates.isEmpty()
                ? androidCandidates : allCandidates;
        String key = ((TreeMap<String, Candidate>) candidates).lastKey();
        Candidate best = candidates.get(key);
        int[] currentVersion = parseVersion(currentText);
        if (currentVersion == null) {
            currentVersion = new int[]{0, 0, 0, 0};
        }
        boolean hasUpdate = compare(best.version, currentVersion) > 0;
        String currentLabel = versionText(currentVersion);
        if (currentLabel.isEmpty()) {
            currentLabel = currentText;
        }
        return new Result(currentLabel, versionText(best.version), hasUpdate,
                best.url, best.notes, "");
    }

    private static String get(String urlText) throws Exception {
        HttpURLConnection connection = null;
        try {
            URL url = new URL(urlText);
            connection = (HttpURLConnection) url.openConnection();
            connection.setConnectTimeout(7000);
            connection.setReadTimeout(8000);
            connection.setRequestMethod("GET");
            connection.setRequestProperty("User-Agent", "ChesterDownloadManager-Android/1.6.0");
            connection.setRequestProperty("Accept", "application/vnd.github+json");
            int code = connection.getResponseCode();
            InputStream stream = (code >= 200 && code < 300)
                    ? connection.getInputStream() : connection.getErrorStream();
            if (stream == null) {
                throw new Exception("HTTP " + code);
            }
            StringBuilder builder = new StringBuilder();
            BufferedReader reader = new BufferedReader(
                    new InputStreamReader(stream, StandardCharsets.UTF_8));
            char[] buffer = new char[4096];
            int count;
            while ((count = reader.read(buffer)) > 0) {
                builder.append(buffer, 0, count);
            }
            reader.close();
            if (code < 200 || code >= 300) {
                throw new Exception("HTTP " + code);
            }
            return builder.toString();
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    private static int[] parseVersion(String value) {
        if (value == null) {
            return null;
        }
        Matcher matcher = VERSION_PATTERN.matcher(value);
        if (!matcher.find()) {
            return null;
        }
        String[] parts = matcher.group(1).split("\\.");
        int[] version = new int[]{0, 0, 0, 0};
        for (int i = 0; i < parts.length && i < version.length; i++) {
            try {
                version[i] = Integer.parseInt(parts[i]);
            } catch (NumberFormatException exc) {
                return null;
            }
        }
        return version;
    }

    private static int compare(int[] a, int[] b) {
        for (int i = 0; i < 4; i++) {
            int left = i < a.length ? a[i] : 0;
            int right = i < b.length ? b[i] : 0;
            if (left != right) {
                return left < right ? -1 : 1;
            }
        }
        return 0;
    }

    private static String versionText(int[] version) {
        StringBuilder builder = new StringBuilder();
        int length = version.length == 4 && version[3] == 0 ? 3 : version.length;
        for (int i = 0; i < length; i++) {
            if (i > 0) {
                builder.append('.');
            }
            builder.append(version[i]);
        }
        return builder.toString();
    }

    private static String versionKey(int[] version) {
        StringBuilder builder = new StringBuilder();
        for (int i = 0; i < 4; i++) {
            if (i > 0) {
                builder.append('.');
            }
            builder.append(String.format(java.util.Locale.ROOT, "%04d", version[i]));
        }
        return builder.toString();
    }
}
