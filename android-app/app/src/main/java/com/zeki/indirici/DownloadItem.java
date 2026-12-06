package com.zeki.indirici;

import android.net.Uri;

public final class DownloadItem {

    public final Uri uri;
    public final String name;
    public final long size;
    public final long modified;
    public final String mime;

    public DownloadItem(Uri uri, String name, long size, long modified, String mime) {
        this.uri = uri;
        this.name = name;
        this.size = size;
        this.modified = modified;
        this.mime = mime;
    }
}
