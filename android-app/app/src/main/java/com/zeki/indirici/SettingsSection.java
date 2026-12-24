package com.zeki.indirici;

import android.app.DownloadManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import com.google.android.material.button.MaterialButton;
import com.google.android.material.switchmaterial.SwitchMaterial;

/** Ayarlar: motor, depolama, tarayıcı ve indirme varsayılanları. */
public final class SettingsSection {

    private static final String DEFAULT_HOME = "https://www.google.com";
    private static final String[] VIDEO_OPTIONS =
            {"1080p", "2160p", "1440p", "720p", "480p", "360p", "En iyi"};
    private static final String[] AUDIO_OPTIONS =
            {"192 kbps", "320 kbps", "256 kbps", "128 kbps"};

    private final MainActivity activity;
    private final DownloadEngine engine;
    private final SharedPreferences prefs;

    private final TextView tvEngineVersion;
    private final TextView tvUpdateStatus;
    private final TextView tvStorage;
    private final EditText etHomepage;
    private final SwitchMaterial swCookies;
    private final SwitchMaterial swDefaultAudio;
    private final Spinner spDefaultQuality;
    private final MaterialButton btnUpdate;
    private final TextView tvAboutVersion;
    private final TextView tvAppUpdateStatus;
    private final MaterialButton btnCheckAppUpdate;
    private final MaterialButton btnOpenAppUpdate;

    private boolean binding;
    private boolean updateBusy;
    private boolean updateAutoChecked;
    private String updateUrl = "";

    public SettingsSection(MainActivity activity, View root) {
        this.activity = activity;
        this.engine = DownloadEngine.get(activity);
        this.prefs = activity.getSharedPreferences("crow", Context.MODE_PRIVATE);

        tvEngineVersion = root.findViewById(R.id.settingsEngineVersion);
        tvUpdateStatus = root.findViewById(R.id.settingsUpdateStatus);
        tvStorage = root.findViewById(R.id.settingsStoragePath);
        etHomepage = root.findViewById(R.id.settingsHomepage);
        swCookies = root.findViewById(R.id.settingsUseCookies);
        swDefaultAudio = root.findViewById(R.id.settingsDefaultAudio);
        spDefaultQuality = root.findViewById(R.id.settingsDefaultQuality);
        btnUpdate = root.findViewById(R.id.settingsUpdate);
        tvAboutVersion = root.findViewById(R.id.settingsAboutVersion);
        tvAppUpdateStatus = root.findViewById(R.id.settingsAppUpdateStatus);
        btnCheckAppUpdate = root.findViewById(R.id.settingsCheckAppUpdate);
        btnOpenAppUpdate = root.findViewById(R.id.settingsOpenAppUpdate);

        MaterialButton clearCookies = root.findViewById(R.id.settingsClearCookies);
        MaterialButton openFolder = root.findViewById(R.id.settingsOpenFolder);

        btnUpdate.setOnClickListener(v -> updateEngine());
        btnCheckAppUpdate.setOnClickListener(v -> checkAppUpdate(true));
        btnOpenAppUpdate.setOnClickListener(v -> openUpdatePage());
        clearCookies.setOnClickListener(v -> {
            CookieStore.clear(activity);
            toast(activity.getString(R.string.settings_cleared));
        });
        openFolder.setOnClickListener(v -> openFolder());

        etHomepage.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
            }

            @Override
            public void afterTextChanged(Editable s) {
                if (binding) {
                    return;
                }
                String value = s.toString().trim();
                if (!TextUtils.isEmpty(value)) {
                    prefs.edit().putString("homepage", value).apply();
                }
            }
        });

        swCookies.setOnCheckedChangeListener((buttonView, isChecked) -> {
            if (!binding) {
                prefs.edit().putBoolean("use_browser_cookies", isChecked).apply();
            }
        });

        swDefaultAudio.setOnCheckedChangeListener((buttonView, isChecked) -> {
            if (binding) {
                return;
            }
            prefs.edit().putBoolean("default_audio", isChecked).apply();
            fillQuality(isChecked, qualityFor(isChecked));
        });

        spDefaultQuality.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(android.widget.AdapterView<?> parent, View view,
                                       int position, long id) {
                if (binding || position < 0) {
                    return;
                }
                String value = String.valueOf(parent.getItemAtPosition(position));
                String key = swDefaultAudio.isChecked()
                        ? "default_quality_audio" : "default_quality_video";
                prefs.edit().putString(key, value).apply();
            }

            @Override
            public void onNothingSelected(android.widget.AdapterView<?> parent) {
            }
        });

        refresh();
    }

    public void refresh() {
        if (activity.isFinishing() || activity.isDestroyed()) {
            return;
        }
        binding = true;
        tvStorage.setText(DownloadEngine.folder().getAbsolutePath());
        etHomepage.setText(prefs.getString("homepage", DEFAULT_HOME));
        swCookies.setChecked(prefs.getBoolean("use_browser_cookies", true));
        boolean audio = prefs.getBoolean("default_audio", false);
        swDefaultAudio.setChecked(audio);
        fillQuality(audio, qualityFor(audio));
        spDefaultQuality.post(() -> binding = false);
        refreshVersion();

        tvAboutVersion.setText(activity.getString(
                R.string.settings_about_version, UpdateChecker.currentVersion(activity)));
        UpdateChecker.Result cachedUpdate = UpdateChecker.cachedResult();
        if (cachedUpdate != null) {
            renderAppUpdate(cachedUpdate);
        } else if (!updateAutoChecked && !updateBusy) {
            updateAutoChecked = true;
            checkAppUpdate(false);
        }
    }

    private void checkAppUpdate(boolean force) {
        if (updateBusy) {
            return;
        }
        updateBusy = true;
        btnCheckAppUpdate.setEnabled(false);
        btnOpenAppUpdate.setVisibility(View.GONE);
        tvAppUpdateStatus.setText(R.string.settings_app_update_checking);
        tvAppUpdateStatus.setTextColor(activity.getColor(R.color.text_dim));
        final Context appContext = activity.getApplicationContext();
        new Thread(() -> {
            final UpdateChecker.Result result = UpdateChecker.check(appContext, force);
            activity.runOnUiThread(() -> {
                updateBusy = false;
                if (activity.isFinishing() || activity.isDestroyed()) {
                    return;
                }
                btnCheckAppUpdate.setEnabled(true);
                renderAppUpdate(result);
            });
        }, "chester-app-update").start();
    }

    private void renderAppUpdate(UpdateChecker.Result result) {
        if (result == null) {
            return;
        }
        if (result.error != null && !result.error.isEmpty() && result.latest.isEmpty()) {
            tvAppUpdateStatus.setText(result.error);
            tvAppUpdateStatus.setTextColor(activity.getColor(R.color.danger));
            btnOpenAppUpdate.setVisibility(View.GONE);
            return;
        }
        if (result.hasUpdate) {
            tvAppUpdateStatus.setText(activity.getString(
                    R.string.settings_app_update_available, "v" + result.latest));
            tvAppUpdateStatus.setTextColor(activity.getColor(R.color.success));
            updateUrl = result.url;
            btnOpenAppUpdate.setVisibility(View.VISIBLE);
            return;
        }
        tvAppUpdateStatus.setText(activity.getString(
                R.string.settings_app_update_current, "v" + result.current));
        tvAppUpdateStatus.setTextColor(activity.getColor(R.color.text_dim));
        btnOpenAppUpdate.setVisibility(View.GONE);
    }

    private void openUpdatePage() {
        if (TextUtils.isEmpty(updateUrl)) {
            return;
        }
        try {
            activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(updateUrl)));
        } catch (Exception exc) {
            activity.openInBrowser(updateUrl);
        }
    }

    public void onEngineReady(String error) {
        if (activity.isFinishing() || activity.isDestroyed()) {
            return;
        }
        if (error == null) {
            tvEngineVersion.setText(R.string.settings_engine_ready);
            refreshVersion();
        } else {
            tvEngineVersion.setText("Şu an kullanılamıyor");
        }
    }

    private void refreshVersion() {
        new Thread(() -> {
            final String version = engine.version();
            activity.runOnUiThread(() -> {
                if (activity.isFinishing() || activity.isDestroyed()) {
                    return;
                }
                tvEngineVersion.setText(version == null
                        ? activity.getString(R.string.settings_engine_not_ready)
                        : activity.getString(R.string.settings_engine_ready));
            });
        }, "crow-version").start();
    }

    private String qualityFor(boolean audio) {
        String value = prefs.getString(
                audio ? "default_quality_audio" : "default_quality_video", "");
        if (TextUtils.isEmpty(value)) {
            value = prefs.getString("default_quality", "");
        }
        return value;
    }

    private void fillQuality(boolean audio, String selected) {
        String[] options = audio ? AUDIO_OPTIONS : VIDEO_OPTIONS;
        ArrayAdapter<String> adapter = new ArrayAdapter<>(
                activity, android.R.layout.simple_spinner_item, options);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spDefaultQuality.setAdapter(adapter);
        int index = 0;
        if (!TextUtils.isEmpty(selected)) {
            for (int i = 0; i < options.length; i++) {
                if (options[i].equals(selected)) {
                    index = i;
                    break;
                }
            }
        }
        spDefaultQuality.setSelection(index);
    }

    private void updateEngine() {
        btnUpdate.setEnabled(false);
        tvUpdateStatus.setText(R.string.settings_update_running);
        engine.update(message -> {
            if (activity.isFinishing() || activity.isDestroyed()) {
                return;
            }
            btnUpdate.setEnabled(true);
            tvUpdateStatus.setText(message);
            refreshVersion();
        });
    }

    private void openFolder() {
        try {
            activity.startActivity(new Intent(DownloadManager.ACTION_VIEW_DOWNLOADS));
        } catch (Exception e) {
            toast(DownloadEngine.folder().getAbsolutePath());
        }
    }

    private void toast(String message) {
        Toast.makeText(activity, message, Toast.LENGTH_SHORT).show();
    }
}
