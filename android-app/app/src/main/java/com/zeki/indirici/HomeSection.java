package com.zeki.indirici;

import android.view.View;
import android.widget.TextView;

import androidx.core.content.ContextCompat;

/** Ana sayfa: bölümlere giriş ve canlı istatistikler. */
public final class HomeSection {

    private final MainActivity activity;
    private final TextView downloads;
    private final TextView engineState;
    private boolean refreshing;

    public HomeSection(MainActivity activity, View root) {
        this.activity = activity;
        downloads = root.findViewById(R.id.homeDownloadsCount);
        engineState = root.findViewById(R.id.homeEngineState);

        root.findViewById(R.id.btnHomeVideo).setOnClickListener(
                v -> activity.showSection(MainActivity.SECTION_VIDEO));
        root.findViewById(R.id.btnHomeBrowser).setOnClickListener(
                v -> activity.showSection(MainActivity.SECTION_BROWSER));
        root.findViewById(R.id.homeCardVideo).setOnClickListener(
                v -> activity.showSection(MainActivity.SECTION_VIDEO));
        root.findViewById(R.id.homeCardBrowser).setOnClickListener(
                v -> activity.showSection(MainActivity.SECTION_BROWSER));
        root.findViewById(R.id.homeCardDownloads).setOnClickListener(
                v -> activity.showSection(MainActivity.SECTION_DOWNLOADS));

        refresh();
    }

    public void refresh() {
        if (refreshing) {
            return;
        }
        refreshing = true;
        new Thread(() -> {
            final int count = DownloadsRepository.count(activity);
            activity.runOnUiThread(() -> {
                refreshing = false;
                if (activity.isFinishing() || activity.isDestroyed()) {
                    return;
                }
                downloads.setText(String.valueOf(count));
            });
        }, "crow-home").start();
    }

    public void onEngineReady(String error) {
        if (activity.isFinishing() || activity.isDestroyed()) {
            return;
        }
        boolean ready = error == null;
        engineState.setText(ready ? R.string.home_ready : R.string.home_waiting);
        engineState.setTextColor(ContextCompat.getColor(
                activity, ready ? R.color.success : R.color.danger));
    }
}
