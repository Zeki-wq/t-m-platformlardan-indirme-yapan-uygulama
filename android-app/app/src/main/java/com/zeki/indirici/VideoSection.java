package com.zeki.indirici;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.text.TextUtils;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.RadioGroup;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.content.ContextCompat;

import com.google.android.material.button.MaterialButton;
import com.google.android.material.progressindicator.LinearProgressIndicator;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Video & müzik bölümü: link, mod, kalite ve indirme akışı. */
public final class VideoSection {

    private static final Pattern URL_PATTERN = Pattern.compile("https?://\\S+");
    private static final String[] VIDEO_OPTIONS =
            {"1080p", "2160p", "1440p", "720p", "480p", "360p", "En iyi"};
    private static final String[] AUDIO_OPTIONS =
            {"192 kbps", "320 kbps", "256 kbps", "128 kbps"};

    private final MainActivity activity;
    private final DownloadEngine engine;
    private final EditText etUrl;
    private final RadioGroup rgMode;
    private final Spinner spQuality;
    private final MaterialButton btnDownload;
    private final MaterialButton btnCancel;
    private final MaterialButton btnUpdate;
    private final LinearProgressIndicator progress;
    private final TextView tvStatus;
    private final TextView tvLast;
    private boolean ready;
    private String pendingUrl;
    private String pendingReferer;
    private String pendingOrigin;
    private String pendingUserAgent;
    private String pendingTitle;

    public VideoSection(MainActivity activity, View root) {
        this.activity = activity;
        this.engine = DownloadEngine.get(activity);

        etUrl = root.findViewById(R.id.etUrl);
        rgMode = root.findViewById(R.id.rgMode);
        spQuality = root.findViewById(R.id.spQuality);
        btnDownload = root.findViewById(R.id.btnDownload);
        btnCancel = root.findViewById(R.id.btnCancel);
        btnUpdate = root.findViewById(R.id.btnUpdate);
        progress = root.findViewById(R.id.progress);
        tvStatus = root.findViewById(R.id.tvStatus);
        tvLast = root.findViewById(R.id.tvLast);

        MaterialButton btnPaste = root.findViewById(R.id.btnPaste);
        MaterialButton btnOpenFolder = root.findViewById(R.id.btnOpenFolder);

        rgMode.setOnCheckedChangeListener(
                (group, checkedId) -> fillQuality(checkedId == R.id.rbAudio, null));
        btnDownload.setOnClickListener(v -> startDownload());
        btnCancel.setOnClickListener(v -> cancelDownload());
        btnPaste.setOnClickListener(v -> pasteFromClipboard());
        btnOpenFolder.setOnClickListener(
                v -> activity.showSection(MainActivity.SECTION_DOWNLOADS));
        btnUpdate.setOnClickListener(v -> updateEngine());

        SharedPreferences prefs = prefs();
        boolean audio = prefs.getBoolean("default_audio", false);
        if (audio) {
            rgMode.check(R.id.rbAudio);
        }
        String qualityKey = audio ? "default_quality_audio" : "default_quality_video";
        String defaultQuality = prefs.getString(qualityKey, "");
        if (TextUtils.isEmpty(defaultQuality)) {
            defaultQuality = prefs.getString("default_quality", "");
        }
        fillQuality(audio, defaultQuality);

        if (engine.isReady()) {
            onEngineReady(null);
        } else {
            tvStatus.setText(R.string.preparing);
            btnDownload.setEnabled(false);
        }
    }

    public void prefill(String url) {
        prefill(url, null, null, null, null);
    }

    public void prefill(String url, String referer, String origin, String userAgent, String title) {
        if (TextUtils.isEmpty(url)) {
            return;
        }
        pendingUrl = url.trim();
        pendingReferer = referer;
        pendingOrigin = origin;
        pendingUserAgent = userAgent;
        pendingTitle = title;
        etUrl.setText(pendingUrl);
        etUrl.setSelection(etUrl.getText() == null ? 0 : etUrl.getText().length());
    }

    public void onEngineReady(String error) {
        if (activity.isFinishing() || activity.isDestroyed()) {
            return;
        }
        ready = error == null;
        if (ready) {
            tvStatus.setTextColor(ContextCompat.getColor(activity, R.color.text_dim));
            tvStatus.setText(R.string.ready);
            btnDownload.setEnabled(!engine.isDownloading());
        } else {
            tvStatus.setTextColor(ContextCompat.getColor(activity, R.color.danger));
            tvStatus.setText("İndirme motoru başlatılamadı: " + error);
            btnDownload.setEnabled(false);
        }
    }

    private SharedPreferences prefs() {
        return activity.getSharedPreferences("crow", Context.MODE_PRIVATE);
    }

    private void fillQuality(boolean audio, String selected) {
        String[] options = audio ? AUDIO_OPTIONS : VIDEO_OPTIONS;
        ArrayAdapter<String> adapter = new ArrayAdapter<>(
                activity, android.R.layout.simple_spinner_item, options);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spQuality.setAdapter(adapter);
        int index = 0;
        if (!TextUtils.isEmpty(selected)) {
            for (int i = 0; i < options.length; i++) {
                if (options[i].equals(selected)) {
                    index = i;
                    break;
                }
            }
        }
        spQuality.setSelection(index);
    }

    private void setBusy(boolean busy) {
        btnDownload.setEnabled(ready && !busy);
        btnCancel.setVisibility(busy ? View.VISIBLE : View.GONE);
        etUrl.setEnabled(!busy);
        spQuality.setEnabled(!busy);
        for (int i = 0; i < rgMode.getChildCount(); i++) {
            rgMode.getChildAt(i).setEnabled(!busy);
        }
        progress.setVisibility(busy ? View.VISIBLE : View.INVISIBLE);
        if (!busy) {
            progress.setProgress(0);
        }
    }

    private void startDownload() {
        if (engine.isDownloading()) {
            return;
        }
        if (!ready) {
            toast(activity.getString(R.string.preparing));
            return;
        }

        CharSequence raw = etUrl.getText();
        final String url = raw == null ? "" : raw.toString().trim();
        if (!url.startsWith("http")) {
            etUrl.setError(activity.getString(R.string.url_required));
            return;
        }

        final boolean audio = rgMode.getCheckedRadioButtonId() == R.id.rbAudio;
        final String quality = String.valueOf(spQuality.getSelectedItem());
        prefs().edit()
                .putBoolean("default_audio", audio)
                .putString(audio ? "default_quality_audio" : "default_quality_video", quality)
                .apply();

        setBusy(true);
        tvLast.setText("");
        tvStatus.setTextColor(ContextCompat.getColor(activity, R.color.text_dim));
        tvStatus.setText("Başlatılıyor…");

        boolean sameContext = url.equals(pendingUrl);
        String ref = sameContext ? pendingReferer : null;
        String orig = sameContext ? pendingOrigin : null;
        String ua = sameContext ? pendingUserAgent : null;
        String title = sameContext ? pendingTitle : null;

        boolean started = engine.download(
                url, audio, quality, ref, orig, ua, title,
                (percent, text) -> {
                    if (activity.isFinishing() || activity.isDestroyed()) {
                        return;
                    }
                    progress.setProgress(percent);
                    if (!text.isEmpty()) {
                        tvStatus.setText(DownloadEngine.shorten(text, 120));
                    } else if (percent > 0) {
                        tvStatus.setText("%" + percent + " indiriliyor…");
                    }
                },
                (saved, error) -> {
                    if (activity.isFinishing() || activity.isDestroyed()) {
                        return;
                    }
                    setBusy(false);
                    if (error != null) {
                        tvStatus.setTextColor(ContextCompat.getColor(activity, R.color.danger));
                        tvStatus.setText(error);
                    } else if (saved.isEmpty()) {
                        tvStatus.setTextColor(ContextCompat.getColor(activity, R.color.danger));
                        tvStatus.setText("İndirme bitti ama dosya bulunamadı. Linki kontrol et.");
                    } else {
                        progress.setVisibility(View.VISIBLE);
                        progress.setProgress(100);
                        tvStatus.setTextColor(ContextCompat.getColor(activity, R.color.success));
                        tvStatus.setText("Tamamlandı");
                        tvLast.setText("Kaydedildi:\n" + TextUtils.join("\n", saved));
                        activity.onDownloadsChanged();
                    }
                });

        if (!started) {
            setBusy(false);
            toast(activity.getString(R.string.preparing));
        }
    }

    private void cancelDownload() {
        engine.cancel();
        tvStatus.setText("İptal ediliyor…");
    }

    private void updateEngine() {
        btnUpdate.setEnabled(false);
        tvStatus.setTextColor(ContextCompat.getColor(activity, R.color.text_dim));
        tvStatus.setText("Motor güncelleniyor…");
        engine.update(message -> {
            if (activity.isFinishing() || activity.isDestroyed()) {
                return;
            }
            btnUpdate.setEnabled(true);
            tvStatus.setText(message);
            toast(message);
        });
    }

    private void pasteFromClipboard() {
        ClipboardManager manager =
                (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
        if (manager == null || !manager.hasPrimaryClip()) {
            toast(activity.getString(R.string.paste_empty));
            return;
        }
        ClipData clip = manager.getPrimaryClip();
        if (clip == null || clip.getItemCount() == 0) {
            toast(activity.getString(R.string.paste_empty));
            return;
        }
        CharSequence text = clip.getItemAt(0).coerceToText(activity);
        if (TextUtils.isEmpty(text)) {
            toast(activity.getString(R.string.paste_empty));
            return;
        }
        String value = text.toString();
        Matcher matcher = URL_PATTERN.matcher(value);
        if (matcher.find()) {
            value = matcher.group();
        }
        etUrl.setText(value.trim());
    }

    private void toast(String message) {
        Toast.makeText(activity, message, Toast.LENGTH_SHORT).show();
    }
}
