package com.zeki.indirici;

import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageButton;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.google.android.material.button.MaterialButton;

import java.text.DateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/** İndirilenler: Download/Crow klasörünü listeler ve dosyaları açar. */
public final class DownloadsSection {

    private final MainActivity activity;
    private final RecyclerView list;
    private final TextView empty;
    private final TextView count;
    private final Adapter adapter = new Adapter();
    private boolean loading;

    public DownloadsSection(MainActivity activity, View root) {
        this.activity = activity;
        list = root.findViewById(R.id.downloadsList);
        empty = root.findViewById(R.id.downloadsEmpty);
        count = root.findViewById(R.id.downloadsCount);

        list.setLayoutManager(new LinearLayoutManager(activity));
        list.setAdapter(adapter);

        ImageButton refresh = root.findViewById(R.id.btnDownloadsRefresh);
        ImageButton folder = root.findViewById(R.id.btnDownloadsFolder);
        refresh.setOnClickListener(v -> refresh());
        folder.setOnClickListener(v -> openFolder());

        refresh();
    }

    public void refresh() {
        if (loading) {
            return;
        }
        loading = true;
        new Thread(() -> {
            final List<DownloadItem> items = DownloadsRepository.load(activity);
            activity.runOnUiThread(() -> {
                loading = false;
                if (activity.isFinishing() || activity.isDestroyed()) {
                    return;
                }
                adapter.setItems(items);
                empty.setVisibility(items.isEmpty() ? View.VISIBLE : View.GONE);
                count.setText(activity.getString(R.string.downloads_count, items.size()));
            });
        }, "crow-downloads").start();
    }

    private void open(DownloadItem item) {
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(item.uri, item.mime);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            activity.startActivity(intent);
        } catch (ActivityNotFoundException e) {
            Toast.makeText(activity, R.string.downloads_open_failed, Toast.LENGTH_SHORT).show();
        }
    }

    private void openFolder() {
        try {
            activity.startActivity(new Intent(DownloadManager.ACTION_VIEW_DOWNLOADS));
        } catch (Exception e) {
            Toast.makeText(activity, DownloadEngine.folder().getAbsolutePath(),
                    Toast.LENGTH_LONG).show();
        }
    }

    private final class Adapter extends RecyclerView.Adapter<Holder> {

        private final List<DownloadItem> items = new ArrayList<>();

        void setItems(List<DownloadItem> next) {
            items.clear();
            items.addAll(next);
            notifyDataSetChanged();
        }

        @NonNull
        @Override
        public Holder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            View view = LayoutInflater.from(parent.getContext())
                    .inflate(R.layout.item_download, parent, false);
            return new Holder(view);
        }

        @Override
        public void onBindViewHolder(@NonNull Holder holder, int position) {
            DownloadItem item = items.get(position);
            holder.bind(item);
        }

        @Override
        public int getItemCount() {
            return items.size();
        }
    }

    private final class Holder extends RecyclerView.ViewHolder {

        private final TextView name;
        private final TextView meta;
        private final MaterialButton open;

        Holder(@NonNull View itemView) {
            super(itemView);
            name = itemView.findViewById(R.id.itemName);
            meta = itemView.findViewById(R.id.itemMeta);
            open = itemView.findViewById(R.id.itemOpen);
        }

        void bind(DownloadItem item) {
            name.setText(item.name);
            meta.setText(formatSize(item.size) + " · "
                    + DateFormat.getDateInstance(DateFormat.MEDIUM)
                    .format(new Date(item.modified)));
            View.OnClickListener listener = v -> open(item);
            itemView.setOnClickListener(listener);
            open.setOnClickListener(listener);
        }
    }

    private static String formatSize(long bytes) {
        if (bytes < 1024) {
            return bytes + " B";
        }
        double value = bytes;
        String[] units = {"KB", "MB", "GB", "TB"};
        int unit = -1;
        while (value >= 1024 && unit < units.length - 1) {
            value /= 1024;
            unit++;
        }
        return String.format(Locale.getDefault(), "%.1f %s", value, units[unit]);
    }
}
