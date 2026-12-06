package com.zeki.indirici;

import android.content.Context;
import android.net.Uri;
import android.text.TextUtils;
import android.webkit.CookieManager;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;

/** Tarayıcıda giriş yapılan sitelerin çerezlerini yt-dlp biçimine çevirir. */
public final class CookieStore {

    private CookieStore() {
    }

    public static File file(Context context) {
        return new File(context.getFilesDir(), "cookies.txt");
    }

    public static int export(Context context, String url) {
        return exportMultiple(context, url);
    }

    /** Sayfa ve medya CDN alan adlarının çerezlerini tek cookies.txt dosyasına yazar. */
    public static int exportMultiple(Context context, String... urls) {
        if (urls == null || urls.length == 0) {
            return 0;
        }
        StringBuilder builder = new StringBuilder("# Netscape HTTP Cookie File\n");
        java.util.Set<String> seenDomains = new java.util.HashSet<>();
        int count = 0;
        for (String url : urls) {
            if (TextUtils.isEmpty(url)) {
                continue;
            }
            Uri uri = Uri.parse(url);
            String host = uri.getHost();
            if (TextUtils.isEmpty(host)) {
                continue;
            }
            String domain = host.startsWith("www.") ? host.substring(4) : host;
            if (!seenDomains.add(domain)) {
                continue;
            }
            String cookie = CookieManager.getInstance().getCookie(url);
            if (TextUtils.isEmpty(cookie)) {
                continue;
            }
            for (String part : cookie.split(";")) {
                String pair = part.trim();
                int eq = pair.indexOf('=');
                if (eq <= 0) {
                    continue;
                }
                String name = pair.substring(0, eq).trim();
                String value = pair.substring(eq + 1).trim();
                if (name.isEmpty()) {
                    continue;
                }
                builder.append('.').append(domain).append('\t')
                        .append("TRUE").append('\t')
                        .append('/').append('\t')
                        .append("FALSE").append('\t')
                        .append("0").append('\t')
                        .append(name).append('\t')
                        .append(value).append('\n');
                count++;
            }
        }
        if (count == 0) {
            return 0;
        }

        try (FileOutputStream out = new FileOutputStream(file(context), false)) {
            out.write(builder.toString().getBytes(StandardCharsets.UTF_8));
            out.flush();
        } catch (IOException e) {
            return 0;
        }
        return count;
    }

    public static void clear(Context context) {
        CookieManager manager = CookieManager.getInstance();
        manager.removeAllCookies(null);
        manager.flush();
        File cookies = file(context);
        if (cookies.exists()) {
            //noinspection ResultOfMethodCallIgnored
            cookies.delete();
        }
    }
}
