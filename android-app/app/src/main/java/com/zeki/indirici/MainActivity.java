package com.zeki.indirici;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.text.TextUtils;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;

import com.google.android.material.bottomnavigation.BottomNavigationView;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Chester Download Manager mobil kabuğu: ana sayfa, video, tarayıcı, indirilenler, ayarlar. */
public class MainActivity extends AppCompatActivity {

    public static final int SECTION_HOME = 0;
    public static final int SECTION_VIDEO = 1;
    public static final int SECTION_BROWSER = 2;
    public static final int SECTION_DOWNLOADS = 3;
    public static final int SECTION_SETTINGS = 4;

    private static final Pattern URL_PATTERN = Pattern.compile("https?://\\S+");

    private View[] sections;
    private BottomNavigationView bottomNav;
    private int currentSection = SECTION_HOME;
    private boolean navSuppressed;
    private boolean openedAsBrowser;

    private HomeSection home;
    private VideoSection video;
    private BrowserSection browser;
    private DownloadsSection downloads;
    private SettingsSection settings;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        sections = new View[]{
                findViewById(R.id.sectionHome),
                findViewById(R.id.sectionVideo),
                findViewById(R.id.sectionBrowser),
                findViewById(R.id.sectionDownloads),
                findViewById(R.id.sectionSettings)
        };
        bottomNav = findViewById(R.id.bottomNav);

        home = new HomeSection(this, sections[SECTION_HOME]);
        video = new VideoSection(this, sections[SECTION_VIDEO]);
        browser = new BrowserSection(this, sections[SECTION_BROWSER]);
        downloads = new DownloadsSection(this, sections[SECTION_DOWNLOADS]);
        settings = new SettingsSection(this, sections[SECTION_SETTINGS]);

        bottomNav.setOnItemSelectedListener(item -> {
            if (navSuppressed) {
                return true;
            }
            showSection(sectionForItem(item.getItemId()));
            return true;
        });

        showSection(SECTION_HOME);
        handleIntent(getIntent());
        askLegacyPermission();

        DownloadEngine engine = DownloadEngine.get(this);
        engine.init(error -> {
            if (isFinishing() || isDestroyed()) {
                return;
            }
            video.onEngineReady(error);
            home.onEngineReady(error);
            settings.onEngineReady(error);
        });

        checkAppUpdateOnStart();
    }

    private void checkAppUpdateOnStart() {
        UpdateChecker.Result cached = UpdateChecker.cachedResult();
        if (cached != null) {
            maybeNotifyUpdate(cached);
            return;
        }
        final Context appContext = getApplicationContext();
        new Thread(() -> {
            final UpdateChecker.Result result = UpdateChecker.check(appContext, false);
            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                maybeNotifyUpdate(result);
            });
        }, "chester-update").start();
    }

    private void maybeNotifyUpdate(UpdateChecker.Result result) {
        if (result == null || !result.hasUpdate || TextUtils.isEmpty(result.latest)) {
            return;
        }
        android.content.SharedPreferences prefs =
                getSharedPreferences("crow", Context.MODE_PRIVATE);
        if (result.latest.equals(prefs.getString("notified_update_version", ""))) {
            return;
        }
        prefs.edit().putString("notified_update_version", result.latest).apply();
        Toast.makeText(this,
                "Yeni sürüm mevcut: v" + result.latest + " · Ayarlar'dan güncelleyebilirsin.",
                Toast.LENGTH_LONG).show();
    }

    public void showSection(int index) {
        if (index < 0 || index >= sections.length) {
            return;
        }
        currentSection = index;
        for (int i = 0; i < sections.length; i++) {
            sections[i].setVisibility(i == index ? View.VISIBLE : View.GONE);
        }
        navSuppressed = true;
        bottomNav.setSelectedItemId(itemForSection(index));
        navSuppressed = false;

        if (index == SECTION_HOME) {
            home.refresh();
        } else if (index == SECTION_BROWSER) {
            browser.onShown();
        } else if (index == SECTION_DOWNLOADS) {
            downloads.refresh();
        } else if (index == SECTION_SETTINGS) {
            settings.refresh();
        }
        hideKeyboard();
    }

    public void openInVideo(String url) {
        openInVideo(url, null, null, null, null);
    }

    public void openInVideo(String url, String referer, String origin,
                            String userAgent, String title) {
        if (TextUtils.isEmpty(url)) {
            return;
        }
        video.prefill(url, referer, origin, userAgent, title);
        showSection(SECTION_VIDEO);
    }

    public void openInBrowser(String url) {
        showSection(SECTION_BROWSER);
        if (!TextUtils.isEmpty(url)) {
            browser.loadUrl(url);
        }
    }

    public void onDownloadsChanged() {
        downloads.refresh();
        home.refresh();
    }

    private int sectionForItem(int itemId) {
        if (itemId == R.id.nav_video) {
            return SECTION_VIDEO;
        }
        if (itemId == R.id.nav_browser) {
            return SECTION_BROWSER;
        }
        if (itemId == R.id.nav_downloads) {
            return SECTION_DOWNLOADS;
        }
        if (itemId == R.id.nav_settings) {
            return SECTION_SETTINGS;
        }
        return SECTION_HOME;
    }

    private int itemForSection(int index) {
        switch (index) {
            case SECTION_VIDEO:
                return R.id.nav_video;
            case SECTION_BROWSER:
                return R.id.nav_browser;
            case SECTION_DOWNLOADS:
                return R.id.nav_downloads;
            case SECTION_SETTINGS:
                return R.id.nav_settings;
            case SECTION_HOME:
            default:
                return R.id.nav_home;
        }
    }

    private void hideKeyboard() {
        InputMethodManager manager =
                (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        View focus = getCurrentFocus();
        if (manager != null && focus != null) {
            manager.hideSoftInputFromWindow(focus.getWindowToken(), 0);
        }
    }

    private void handleIntent(Intent intent) {
        if (intent == null) {
            return;
        }
        boolean fromBrowserAlias = intent.getComponent() != null
                && intent.getComponent().getClassName().endsWith("BrowserLauncherActivity");
        if (fromBrowserAlias) {
            openedAsBrowser = true;
            if (Intent.ACTION_VIEW.equals(intent.getAction()) && intent.getData() != null) {
                openInBrowser(intent.getData().toString());
            } else {
                showSection(SECTION_BROWSER);
            }
            return;
        }

        openedAsBrowser = false;
        String text = null;
        if (Intent.ACTION_SEND.equals(intent.getAction())) {
            text = intent.getStringExtra(Intent.EXTRA_TEXT);
        } else if (Intent.ACTION_VIEW.equals(intent.getAction())
                && intent.getData() != null) {
            openInBrowser(intent.getData().toString());
            return;
        }
        if (TextUtils.isEmpty(text)) {
            return;
        }
        Matcher matcher = URL_PATTERN.matcher(text);
        if (matcher.find()) {
            text = matcher.group();
        }
        openInVideo(text.trim());
    }

    @Override
    protected void onNewIntent(@NonNull Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleIntent(intent);
    }

    @Override
    protected void onResume() {
        super.onResume();
        home.refresh();
        if (currentSection == SECTION_DOWNLOADS) {
            downloads.refresh();
        }
    }

    @Override
    public void onBackPressed() {
        if (currentSection == SECTION_BROWSER && browser.canGoBack()) {
            browser.goBack();
            return;
        }
        if (openedAsBrowser && currentSection == SECTION_BROWSER) {
            super.onBackPressed();
            return;
        }
        if (currentSection != SECTION_HOME) {
            showSection(SECTION_HOME);
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        browser.destroy();
        super.onDestroy();
    }

    private void askLegacyPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            return;
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.WRITE_EXTERNAL_STORAGE)
                != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(
                    this, new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, 100);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, @NonNull String[] permissions,
                                           @NonNull int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == 100 && grantResults.length > 0
                && grantResults[0] != PackageManager.PERMISSION_GRANTED) {
            Toast.makeText(this, R.string.downloads_legacy_permission, Toast.LENGTH_LONG).show();
        }
    }
}
