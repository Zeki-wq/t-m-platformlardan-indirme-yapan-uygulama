package com.zeki.indirici;

import android.content.ContentUris;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;

import androidx.annotation.RequiresApi;
import androidx.core.content.FileProvider;

import java.io.File;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;

/** Download/Crow (ve eski Download/Indirici) klasöründeki dosyaları listeler. */
public final class DownloadsRepository {

    private static final String[] FOLDERS = {"Crow", "Indirici"};

    private DownloadsRepository() {
    }

    public static List<DownloadItem> load(Context context) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                List<DownloadItem> items = loadMediaStore(context);
                if (!items.isEmpty()) {
                    return items;
                }
            }
            return loadLegacy(context);
        } catch (Throwable e) {
            return new ArrayList<>();
        }
    }

    public static int count(Context context) {
        return load(context).size();
    }

    @RequiresApi(Build.VERSION_CODES.Q)
    private static List<DownloadItem> loadMediaStore(Context context) {
        List<DownloadItem> items = new ArrayList<>();
        Uri collection = MediaStore.Downloads.EXTERNAL_CONTENT_URI;
        String[] projection = {
                MediaStore.MediaColumns._ID,
                MediaStore.MediaColumns.DISPLAY_NAME,
                MediaStore.MediaColumns.SIZE,
                MediaStore.MediaColumns.DATE_MODIFIED,
                MediaStore.MediaColumns.MIME_TYPE
        };
        String relative = MediaStore.MediaColumns.RELATIVE_PATH;
        String selection = "(" + relative + " LIKE ? OR " + relative + " LIKE ?)";
        String[] args = {"Download/Crow/%", "Download/Indirici/%"};

        try (Cursor cursor = context.getContentResolver().query(
                collection, projection, selection, args,
                MediaStore.MediaColumns.DATE_MODIFIED + " DESC")) {
            if (cursor == null) {
                return items;
            }
            int idIndex = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns._ID);
            int nameIndex = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DISPLAY_NAME);
            int sizeIndex = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.SIZE);
            int dateIndex = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DATE_MODIFIED);
            int mimeIndex = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.MIME_TYPE);

            while (cursor.moveToNext()) {
                long id = cursor.getLong(idIndex);
                String name = cursor.getString(nameIndex);
                if (name == null) {
                    name = "dosya";
                }
                long size = cursor.getLong(sizeIndex);
                long modified = cursor.getLong(dateIndex) * 1000L;
                String mime = cursor.getString(mimeIndex);
                if (mime == null) {
                    mime = guessMime(name);
                }
                items.add(new DownloadItem(
                        ContentUris.withAppendedId(collection, id), name, size, modified, mime));
            }
        } catch (Exception ignored) {
            // MediaStore bazı cihazlarda kısıtlı olabilir; aşağıdaki dosya taramasına düşeriz.
        }
        return items;
    }

    private static List<DownloadItem> loadLegacy(Context context) {
        List<DownloadItem> items = new ArrayList<>();
        File downloads = Environment.getExternalStoragePublicDirectory(
                Environment.DIRECTORY_DOWNLOADS);
        for (String folder : FOLDERS) {
            File dir = new File(downloads, folder);
            File[] files = dir.listFiles();
            if (files == null) {
                continue;
            }
            for (File file : files) {
                if (!file.isFile()) {
                    continue;
                }
                Uri uri;
                try {
                    uri = FileProvider.getUriForFile(
                            context, context.getPackageName() + ".fileprovider", file);
                } catch (Exception e) {
                    uri = Uri.fromFile(file);
                }
                items.add(new DownloadItem(
                        uri, file.getName(), file.length(), file.lastModified(), guessMime(file.getName())));
            }
        }
        items.sort((a, b) -> Long.compare(b.modified, a.modified));
        return items;
    }

    private static String guessMime(String name) {
        int dot = name.lastIndexOf('.');
        if (dot >= 0) {
            String ext = name.substring(dot + 1).toLowerCase(Locale.ROOT);
            String mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
            if (mime != null) {
                return mime;
            }
        }
        return "application/octet-stream";
    }

    public static String[] folderNames() {
        return Arrays.copyOf(FOLDERS, FOLDERS.length);
    }
}
