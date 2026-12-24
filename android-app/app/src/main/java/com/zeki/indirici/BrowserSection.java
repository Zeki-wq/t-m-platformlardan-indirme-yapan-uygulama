package com.zeki.indirici;

import android.annotation.SuppressLint;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Environment;
import android.text.TextUtils;
import android.text.format.Formatter;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.URLUtil;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.TextView;
import android.widget.Toast;

import com.google.android.material.button.MaterialButton;
import com.google.android.material.card.MaterialCardView;
import com.google.android.material.chip.Chip;
import com.google.android.material.floatingactionbutton.ExtendedFloatingActionButton;
import com.google.android.material.progressindicator.LinearProgressIndicator;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;

/** Crow Tarayıcı: sekmeler, hızlı erişim, yer imleri, uzun basma menüsü, canlı medya ve dosya yakalama. */
public final class BrowserSection {

    private static final String PREFS = "crow";
    private static final String KEY_BOOKMARKS = "browser_bookmarks";
    private static final String DEFAULT_HOME = "https://www.google.com";
    private static final String DESKTOP_UA =
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    + "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36";

    private static final String[][] QUICK_SITES = {
            {"Google", "https://www.google.com"},
            {"YouTube", "https://m.youtube.com"},
            {"Instagram", "https://www.instagram.com"},
            {"TikTok", "https://www.tiktok.com"},
            {"X", "https://x.com"},
            {"SoundCloud", "https://m.soundcloud.com"},
            {"Dailymotion", "https://www.dailymotion.com"}
    };

    private static final String MEDIA_JS =
            "(function(){try{var out=[];var add=function(u){if(u&&/^https?:/i.test(u)"
                    + "&&out.indexOf(u)<0)out.push(u)};"
                    + "document.querySelectorAll('video,audio').forEach(function(el){"
                    + "add(el.currentSrc);add(el.src);"
                    + "el.querySelectorAll('source').forEach(function(s){add(s.src)})});"
                    + "document.querySelectorAll('a[href]').forEach(function(a){"
                    + "if(/\\.(mp4|webm|mkv|mov|m4v|mp3|m4a|aac|flac|wav|m3u8|mpd)(\\?|#|$)/i"
                    + ".test(a.href))add(a.href)});"
                    + "return JSON.stringify(out.slice(0,16))}catch(e){return '[]'}})()";

    private static final Pattern MEDIA_URL_PATTERN = Pattern.compile(
            "(\\.m3u8|\\.mpd|\\.mp4|\\.webm|\\.mkv|\\.mov|\\.m4v|\\.mp3|\\.m4a|\\.aac|\\.flac|\\.wav|\\.ogg)(\\?|#|$)"
                    + "|[?&]mime=(video|audio)(%2F|/)",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern SEGMENT_EXCLUDE_PATTERN = Pattern.compile(
            "(\\.ts(\\?|#|$)|\\.m4s(\\?|#|$)|init\\.mp4|(?:^|[/_-])(seg|chunk|frag)[_-]?\\d+)",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern KNOWN_VIDEO_SITE_PATTERN = Pattern.compile(
            "https?://(?:www\\.|m\\.)?(?:youtube\\.com/(?:watch|shorts/)|youtu\\.be/"
                    + "|instagram\\.com/(?:reel|p|tv)/|tiktok\\.com/|x\\.com/.+/status/"
                    + "|twitter\\.com/.+/status/|vimeo\\.com/\\d+|dailymotion\\.com/video/"
                    + "|facebook\\.com/(?:watch|reel)|fb\\.watch/|soundcloud\\.com/.+/.+)",
            Pattern.CASE_INSENSITIVE);

    private final MainActivity activity;
    private final WebView webView;
    private final EditText address;
    private final LinearProgressIndicator progress;
    private final LinearLayout tabStrip;
    private final View tabScroll;
    private final LinearLayout quickStrip;
    private final MaterialCardView mediaBar;
    private final ExtendedFloatingActionButton fabMedia;
    private final TextView mediaTitle;
    private final TextView mediaUrl;
    private final ImageButton btnBack;
    private final ImageButton btnForward;
    private final List<Tab> tabs = new ArrayList<>();
    private final List<DetectedMedia> mediaLinks = new ArrayList<>();

    private int currentTab = 0;
    private boolean desktopMode = false;
    private boolean destroyed = false;
    private String currentPageUrl = "";
    private String currentPageTitle = "";

    private static final class Tab {
        String url;
        String title;

        Tab(String url, String title) {
            this.url = url;
            this.title = title;
        }
    }

    private static final class DetectedMedia {
        final String url;
        String referer;
        String origin;
        String userAgent;
        String title;

        DetectedMedia(String url, String referer, String origin, String userAgent, String title) {
            this.url = url;
            this.referer = referer;
            this.origin = origin;
            this.userAgent = userAgent;
            this.title = title;
        }
    }

    public BrowserSection(MainActivity activity, View root) {
        this.activity = activity;
        this.webView = root.findViewById(R.id.webView);
        this.address = root.findViewById(R.id.etAddress);
        this.progress = root.findViewById(R.id.browserProgress);
        this.tabStrip = root.findViewById(R.id.tabStrip);
        this.tabScroll = root.findViewById(R.id.tabScroll);
        this.quickStrip = root.findViewById(R.id.quickStrip);
        this.mediaBar = root.findViewById(R.id.mediaBar);
        this.fabMedia = root.findViewById(R.id.fabMedia);
        this.mediaTitle = root.findViewById(R.id.tvMedia);
        this.mediaUrl = root.findViewById(R.id.tvMediaUrl);
        this.btnBack = root.findViewById(R.id.btnBack);
        this.btnForward = root.findViewById(R.id.btnForward);

        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true);

        setupWebView();
        setupToolbar(root);
        setupQuickStrip();
        setupMediaBar(root);

        String home = homepage();
        tabs.add(new Tab(home, activity.getString(R.string.browser_tab_new)));
        renderTabs();
        loadUrl(home);
    }

    private SharedPreferences prefs() {
        return activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private String homepage() {
        String value = prefs().getString("homepage", DEFAULT_HOME);
        return TextUtils.isEmpty(value) ? DEFAULT_HOME : value;
    }

    private String activeUserAgent() {
        if (desktopMode) {
            return DESKTOP_UA;
        }
        try {
            return webView.getSettings().getUserAgentString();
        } catch (Exception ignored) {
            return "";
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void setupWebView() {
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setBuiltInZoomControls(true);
        settings.setDisplayZoomControls(false);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        settings.setSupportMultipleWindows(false);

        webView.setBackgroundColor(0xFF0A0C10);
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                String scheme = uri.getScheme();
                if ("http".equalsIgnoreCase(scheme) || "https".equalsIgnoreCase(scheme)) {
                    return false;
                }
                try {
                    activity.startActivity(new Intent(Intent.ACTION_VIEW, uri));
                } catch (Exception ignored) {
                    // Harici uygulama yoksa yoksay.
                }
                return true;
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                if (!destroyed && request != null && request.getUrl() != null) {
                    String reqUrl = request.getUrl().toString();
                    if (isSniffedMediaUrl(reqUrl)) {
                        Map<String, String> headers = request.getRequestHeaders();
                        String ref = headerIgnoreCase(headers, "Referer");
                        String orig = headerIgnoreCase(headers, "Origin");
                        String ua = headerIgnoreCase(headers, "User-Agent");
                        webView.post(() -> addDetectedMedia(reqUrl, ref, orig, ua));
                    }
                }
                return super.shouldInterceptRequest(view, request);
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                if (destroyed) {
                    return;
                }
                progress.setVisibility(View.VISIBLE);
                progress.setProgress(0);
                currentPageUrl = url == null ? "" : url;
                currentPageTitle = "";
                mediaLinks.clear();
                mediaBar.setVisibility(View.GONE);
                fabMedia.setVisibility(View.GONE);
                if (!TextUtils.isEmpty(url)) {
                    address.setText(url);
                }
                updateNav();
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                if (destroyed) {
                    return;
                }
                progress.setVisibility(View.INVISIBLE);
                if (!TextUtils.isEmpty(url)) {
                    currentPageUrl = url;
                }
                String title = view.getTitle();
                if (!TextUtils.isEmpty(title)) {
                    currentPageTitle = title.trim();
                }
                saveCurrentTab();
                renderTabs();
                updateNav();
                updateMediaUi();
                scanMedia(false);
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request,
                                        WebResourceError error) {
                if (request.isForMainFrame()) {
                    progress.setVisibility(View.INVISIBLE);
                    toast(activity.getString(R.string.browser_page_error));
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int newProgress) {
                progress.setVisibility(newProgress >= 100 ? View.INVISIBLE : View.VISIBLE);
                progress.setProgress(newProgress);
            }

            @Override
            public void onReceivedTitle(WebView view, String title) {
                if (destroyed) {
                    return;
                }
                if (!TextUtils.isEmpty(title)) {
                    currentPageTitle = title.trim();
                    if (currentTab >= 0 && currentTab < tabs.size()) {
                        tabs.get(currentTab).title = currentPageTitle;
                        renderTabs();
                    }
                }
            }
        });

        webView.setDownloadListener((url, userAgent, contentDisposition, mimeType, contentLength) ->
                handleDownload(url, userAgent, contentDisposition, mimeType, contentLength));

        // Bağlantı ve görsellere uzun basınca 1DM tarzı indirme menüsü aç.
        webView.setOnLongClickListener(v -> {
            WebView.HitTestResult hit = webView.getHitTestResult();
            if (hit == null) {
                return false;
            }
            int type = hit.getType();
            String extra = hit.getExtra();
            if (TextUtils.isEmpty(extra) || !extra.startsWith("http")) {
                return false;
            }
            if (type == WebView.HitTestResult.SRC_ANCHOR_TYPE
                    || type == WebView.HitTestResult.SRC_IMAGE_ANCHOR_TYPE
                    || type == WebView.HitTestResult.IMAGE_TYPE) {
                showLinkContextMenu(extra);
                return true;
            }
            return false;
        });
    }

    private void showLinkContextMenu(String targetUrl) {
        String[] actions = {
                activity.getString(R.string.browser_ctx_new_tab),
                activity.getString(R.string.browser_ctx_download_file),
                activity.getString(R.string.browser_ctx_download_video),
                activity.getString(R.string.browser_ctx_copy_link)
        };
        new AlertDialog.Builder(activity)
                .setTitle(DownloadEngine.shorten(targetUrl, 64))
                .setItems(actions, (dialog, which) -> {
                    switch (which) {
                        case 0:
                            addTab(targetUrl);
                            break;
                        case 1:
                            handleDownload(targetUrl, activeUserAgent(), null, null, -1L);
                            break;
                        case 2:
                            sendToVideoEngine(targetUrl, currentPageUrl, null, activeUserAgent(), currentPageTitle);
                            break;
                        case 3:
                            copyToClipboard(targetUrl);
                            break;
                        default:
                            break;
                    }
                })
                .show();
    }

    private void copyToClipboard(String text) {
        ClipboardManager manager =
                (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
        if (manager != null) {
            manager.setPrimaryClip(ClipData.newPlainText("url", text));
            toast(activity.getString(R.string.browser_link_copied));
        }
    }

    private void setupToolbar(View root) {
        ImageButton refresh = root.findViewById(R.id.btnRefresh);
        ImageButton tabsButton = root.findViewById(R.id.btnTabs);
        ImageButton more = root.findViewById(R.id.btnMore);

        btnBack.setOnClickListener(v -> {
            if (webView.canGoBack()) {
                webView.goBack();
            }
        });
        btnForward.setOnClickListener(v -> {
            if (webView.canGoForward()) {
                webView.goForward();
            }
        });
        refresh.setOnClickListener(v -> webView.reload());
        tabsButton.setOnClickListener(v -> showTabsDialog());
        more.setOnClickListener(this::showMenu);

        address.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_GO
                    || actionId == EditorInfo.IME_ACTION_DONE) {
                navigate();
                return true;
            }
            return false;
        });
        address.setOnFocusChangeListener((v, hasFocus) -> {
            if (hasFocus) {
                address.selectAll();
            }
        });

        updateNav();
    }

    private void setupQuickStrip() {
        if (quickStrip == null) {
            return;
        }
        quickStrip.removeAllViews();
        for (String[] site : QUICK_SITES) {
            final String label = site[0];
            final String targetUrl = site[1];
            Chip chip = new Chip(activity);
            chip.setText(label);
            chip.setTextSize(11f);
            chip.setEnsureMinTouchTargetSize(false);
            chip.setChipMinHeight(dp(28));
            chip.setChipBackgroundColor(ColorStateList.valueOf(activity.getColor(R.color.surface_alt)));
            chip.setTextColor(activity.getColor(R.color.text_dim));
            chip.setChipStrokeWidth(0f);
            chip.setOnClickListener(v -> loadUrl(targetUrl));

            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT);
            params.setMarginEnd(dp(6));
            quickStrip.addView(chip, params);
        }
    }

    private void setupMediaBar(View root) {
        MaterialButton send = root.findViewById(R.id.btnMediaSend);
        MaterialButton download = root.findViewById(R.id.btnMediaDownload);

        fabMedia.setOnClickListener(v -> onMediaFabClick());

        send.setOnClickListener(v -> {
            String url = webView.getUrl();
            if (!TextUtils.isEmpty(url)) {
                sendToVideoEngine(url, url, null, activeUserAgent(), currentPageTitle);
            }
        });
        download.setOnClickListener(v -> {
            if (mediaLinks.isEmpty()) {
                String url = webView.getUrl();
                if (!TextUtils.isEmpty(url)) {
                    sendToVideoEngine(url, url, null, activeUserAgent(), currentPageTitle);
                }
            } else if (mediaLinks.size() == 1) {
                openDetectedMediaAction(mediaLinks.get(0));
            } else {
                showMediaChooser();
            }
        });
    }

    public void onShown() {
        if (destroyed) {
            return;
        }
        if (TextUtils.isEmpty(webView.getUrl())) {
            loadUrl(homepage());
        }
        updateNav();
    }

    public void loadUrl(String url) {
        if (destroyed || TextUtils.isEmpty(url)) {
            return;
        }
        webView.loadUrl(url);
    }

    public boolean canGoBack() {
        return !destroyed && webView.canGoBack();
    }

    public void goBack() {
        if (!destroyed && webView.canGoBack()) {
            webView.goBack();
        }
    }

    private void navigate() {
        String input = address.getText() == null ? "" : address.getText().toString().trim();
        if (input.isEmpty()) {
            return;
        }
        String url;
        if (input.startsWith("http://") || input.startsWith("https://")
                || input.startsWith("about:") || input.startsWith("file:")) {
            url = input;
        } else if (input.contains(" ") || !input.contains(".")) {
            url = "https://www.google.com/search?q=" + Uri.encode(input);
        } else {
            url = "https://" + input;
        }
        hideKeyboard();
        loadUrl(url);
    }

    private void updateNav() {
        if (destroyed) {
            return;
        }
        boolean back = webView.canGoBack();
        boolean forward = webView.canGoForward();
        btnBack.setEnabled(back);
        btnForward.setEnabled(forward);
        btnBack.setAlpha(back ? 1f : 0.35f);
        btnForward.setAlpha(forward ? 1f : 0.35f);
    }

    private void showTabsDialog() {
        saveCurrentTab();
        String[] labels = new String[tabs.size() + 1];
        for (int i = 0; i < tabs.size(); i++) {
            labels[i] = (i == currentTab ? "• " : "") + tabLabel(tabs.get(i));
        }
        labels[tabs.size()] = "+ " + activity.getString(R.string.browser_tab_new);

        new AlertDialog.Builder(activity)
                .setTitle(R.string.browser_tabs)
                .setItems(labels, (dialog, which) -> {
                    if (which == tabs.size()) {
                        addTab(homepage());
                    } else {
                        switchTab(which);
                    }
                })
                .setNegativeButton(R.string.browser_close_tab,
                        (dialog, which) -> closeTab(currentTab))
                .show();
    }

    private void showMenu(View anchor) {
        PopupMenu popup = new PopupMenu(activity, anchor);
        popup.getMenu().add(0, 1, 0, R.string.browser_menu_new_tab);
        popup.getMenu().add(0, 2, 1, R.string.browser_menu_home);
        popup.getMenu().add(0, 7, 2, R.string.browser_menu_scan_media);
        popup.getMenu().add(0, 8, 3, R.string.browser_menu_add_bookmark);
        popup.getMenu().add(0, 9, 4, R.string.browser_menu_bookmarks);
        popup.getMenu().add(0, 4, 5, desktopMode
                ? R.string.browser_menu_mobile : R.string.browser_menu_desktop);
        popup.getMenu().add(0, 5, 6, R.string.browser_menu_cookies);
        popup.getMenu().add(0, 3, 7, R.string.browser_menu_close_tabs);
        popup.getMenu().add(0, 6, 8, R.string.browser_menu_settings);
        popup.setOnMenuItemClickListener(item -> {
            switch (item.getItemId()) {
                case 1:
                    addTab(homepage());
                    return true;
                case 2:
                    loadUrl(homepage());
                    return true;
                case 3:
                    closeAllTabs();
                    return true;
                case 4:
                    toggleDesktop();
                    return true;
                case 5:
                    exportCookies();
                    return true;
                case 6:
                    activity.showSection(MainActivity.SECTION_SETTINGS);
                    return true;
                case 7:
                    scanMedia(true);
                    return true;
                case 8:
                    addCurrentBookmark();
                    return true;
                case 9:
                    showBookmarksDialog();
                    return true;
                default:
                    return false;
            }
        });
        popup.show();
    }

    private JSONArray readBookmarks() {
        String raw = prefs().getString(KEY_BOOKMARKS, "[]");
        try {
            return new JSONArray(raw);
        } catch (JSONException e) {
            return new JSONArray();
        }
    }

    private void addCurrentBookmark() {
        String url = webView.getUrl();
        if (TextUtils.isEmpty(url) || !url.startsWith("http")) {
            return;
        }
        String title = webView.getTitle();
        if (TextUtils.isEmpty(title)) {
            title = url;
        }
        JSONArray arr = readBookmarks();
        for (int i = 0; i < arr.length(); i++) {
            JSONObject obj = arr.optJSONObject(i);
            if (obj != null && url.equals(obj.optString("url"))) {
                toast(activity.getString(R.string.browser_bookmark_added));
                return;
            }
        }
        try {
            JSONObject item = new JSONObject();
            item.put("title", DownloadEngine.shorten(title.trim(), 48));
            item.put("url", url);
            arr.put(item);
            prefs().edit().putString(KEY_BOOKMARKS, arr.toString()).apply();
            toast(activity.getString(R.string.browser_bookmark_added));
        } catch (JSONException ignored) {
            // Yoksay.
        }
    }

    private void showBookmarksDialog() {
        JSONArray arr = readBookmarks();
        if (arr.length() == 0) {
            toast(activity.getString(R.string.browser_bookmarks_empty));
            return;
        }
        String[] labels = new String[arr.length()];
        String[] urls = new String[arr.length()];
        for (int i = 0; i < arr.length(); i++) {
            JSONObject obj = arr.optJSONObject(i);
            String t = obj == null ? "" : obj.optString("title", "");
            String u = obj == null ? "" : obj.optString("url", "");
            labels[i] = TextUtils.isEmpty(t) ? DownloadEngine.shorten(u, 48) : t;
            urls[i] = u;
        }
        new AlertDialog.Builder(activity)
                .setTitle(R.string.browser_menu_bookmarks)
                .setItems(labels, (dialog, which) -> {
                    if (!TextUtils.isEmpty(urls[which])) {
                        loadUrl(urls[which]);
                    }
                })
                .setNeutralButton("Temizle", (dialog, which) ->
                        prefs().edit().putString(KEY_BOOKMARKS, "[]").apply())
                .show();
    }

    private void addTab(String url) {
        saveCurrentTab();
        tabs.add(new Tab(url, activity.getString(R.string.browser_tab_new)));
        currentTab = tabs.size() - 1;
        renderTabs();
        loadUrl(url);
    }

    private void switchTab(int index) {
        if (index < 0 || index >= tabs.size() || index == currentTab) {
            return;
        }
        saveCurrentTab();
        currentTab = index;
        loadUrl(tabs.get(index).url);
        renderTabs();
    }

    private void closeTab(int index) {
        if (tabs.size() <= 1) {
            tabs.clear();
            tabs.add(new Tab(homepage(), activity.getString(R.string.browser_tab_new)));
            currentTab = 0;
            renderTabs();
            loadUrl(homepage());
            return;
        }
        tabs.remove(index);
        if (currentTab > index) {
            currentTab--;
        } else if (currentTab == index) {
            currentTab = Math.min(index, tabs.size() - 1);
        }
        renderTabs();
        loadUrl(tabs.get(currentTab).url);
    }

    private void closeAllTabs() {
        saveCurrentTab();
        tabs.clear();
        tabs.add(new Tab(homepage(), activity.getString(R.string.browser_tab_new)));
        currentTab = 0;
        renderTabs();
        loadUrl(homepage());
    }

    private void saveCurrentTab() {
        if (tabs.isEmpty() || currentTab < 0 || currentTab >= tabs.size()) {
            return;
        }
        String url = webView.getUrl();
        String title = webView.getTitle();
        Tab tab = tabs.get(currentTab);
        if (!TextUtils.isEmpty(url)) {
            tab.url = url;
        }
        if (!TextUtils.isEmpty(title)) {
            tab.title = title;
        }
    }

    private void renderTabs() {
        tabStrip.removeAllViews();
        for (int i = 0; i < tabs.size(); i++) {
            final int index = i;
            Chip chip = new Chip(activity);
            chip.setText(tabLabel(tabs.get(i)));
            chip.setCheckable(true);
            chip.setChecked(i == currentTab);
            chip.setCloseIconVisible(tabs.size() > 1);
            chip.setEnsureMinTouchTargetSize(false);
            chip.setChipBackgroundColor(ColorStateList.valueOf(activity.getColor(
                    i == currentTab ? R.color.accent_soft : R.color.surface_alt)));
            chip.setTextColor(activity.getColor(
                    i == currentTab ? R.color.accent : R.color.text_dim));
            chip.setCloseIconTint(ColorStateList.valueOf(activity.getColor(R.color.text_dim)));
            chip.setOnClickListener(v -> switchTab(index));
            chip.setOnCloseIconClickListener(v -> closeTab(index));

            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT);
            params.setMarginEnd(dp(6));
            tabStrip.addView(chip, params);
        }
        tabScroll.setVisibility(tabs.size() > 1 ? View.VISIBLE : View.GONE);
    }

    private String tabLabel(Tab tab) {
        if (!TextUtils.isEmpty(tab.title) && !tab.title.equals("about:blank")) {
            return DownloadEngine.shorten(tab.title, 26);
        }
        if (!TextUtils.isEmpty(tab.url)) {
            return DownloadEngine.shorten(tab.url, 30);
        }
        return activity.getString(R.string.browser_tab_untitled);
    }

    private void toggleDesktop() {
        desktopMode = !desktopMode;
        WebSettings settings = webView.getSettings();
        settings.setUserAgentString(desktopMode ? DESKTOP_UA : null);
        webView.reload();
        toast(activity.getString(desktopMode
                ? R.string.browser_menu_desktop : R.string.browser_menu_mobile));
    }

    private void exportCookies() {
        int count = CookieStore.export(activity, webView.getUrl());
        toast(activity.getString(count > 0
                ? R.string.browser_cookie_done : R.string.browser_cookie_empty));
    }

    private static String headerIgnoreCase(Map<String, String> headers, String key) {
        if (headers == null || headers.isEmpty()) {
            return "";
        }
        String direct = headers.get(key);
        if (direct != null) {
            return direct;
        }
        for (Map.Entry<String, String> entry : headers.entrySet()) {
            if (entry.getKey() != null && entry.getKey().equalsIgnoreCase(key)) {
                return entry.getValue() == null ? "" : entry.getValue();
            }
        }
        return "";
    }

    private static boolean isSniffedMediaUrl(String url) {
        if (TextUtils.isEmpty(url) || !url.startsWith("http")) {
            return false;
        }
        if (SEGMENT_EXCLUDE_PATTERN.matcher(url).find()) {
            return false;
        }
        return MEDIA_URL_PATTERN.matcher(url).find();
    }

    private static boolean isStreamManifest(String url) {
        if (url == null) {
            return false;
        }
        String low = url.toLowerCase(Locale.ROOT);
        return low.contains(".m3u8") || low.contains(".mpd");
    }

    private void addDetectedMedia(String url, String referer, String origin, String userAgent) {
        if (destroyed || TextUtils.isEmpty(url)) {
            return;
        }
        String effectiveRef = !TextUtils.isEmpty(referer) ? referer : currentPageUrl;
        String effectiveUa = !TextUtils.isEmpty(userAgent) ? userAgent : activeUserAgent();
        for (DetectedMedia existing : mediaLinks) {
            if (existing.url.equals(url)) {
                if (TextUtils.isEmpty(existing.referer) && !TextUtils.isEmpty(effectiveRef)) {
                    existing.referer = effectiveRef;
                }
                if (TextUtils.isEmpty(existing.origin) && !TextUtils.isEmpty(origin)) {
                    existing.origin = origin;
                }
                if (TextUtils.isEmpty(existing.userAgent) && !TextUtils.isEmpty(effectiveUa)) {
                    existing.userAgent = effectiveUa;
                }
                if (TextUtils.isEmpty(existing.title) && !TextUtils.isEmpty(currentPageTitle)) {
                    existing.title = currentPageTitle;
                }
                return;
            }
        }
        if (mediaLinks.size() >= 24) {
            return;
        }
        DetectedMedia item = new DetectedMedia(url, effectiveRef, origin, effectiveUa, currentPageTitle);
        if (isStreamManifest(url)) {
            mediaLinks.add(0, item);
        } else {
            mediaLinks.add(item);
        }
        updateMediaUi();
    }

    private void updateMediaUi() {
        if (destroyed) {
            return;
        }
        if (!mediaLinks.isEmpty()) {
            mediaTitle.setText(activity.getString(
                    R.string.browser_media_found, mediaLinks.size()));
            mediaUrl.setText(DownloadEngine.shorten(mediaLinks.get(0).url, 120));
            mediaBar.setVisibility(View.VISIBLE);
            fabMedia.setText(activity.getString(R.string.browser_fab_count, mediaLinks.size()));
            fabMedia.setVisibility(View.VISIBLE);
            return;
        }
        mediaBar.setVisibility(View.GONE);
        String pageUrl = webView.getUrl();
        if (!TextUtils.isEmpty(pageUrl) && KNOWN_VIDEO_SITE_PATTERN.matcher(pageUrl).find()) {
            fabMedia.setText(activity.getString(R.string.browser_fab_download));
            fabMedia.setVisibility(View.VISIBLE);
        } else {
            fabMedia.setVisibility(View.GONE);
        }
    }

    private void exportCookiesIfEnabled(String... urls) {
        if (prefs().getBoolean("use_browser_cookies", true)) {
            CookieStore.exportMultiple(activity, urls);
        }
    }

    private void sendToVideoEngine(String url, String referer, String origin,
                                   String userAgent, String title) {
        String pageUrl = webView.getUrl();
        exportCookiesIfEnabled(pageUrl, url);
        activity.openInVideo(url, referer, origin, userAgent, title);
    }

    private void openDetectedMediaAction(DetectedMedia media) {
        if (media == null) {
            return;
        }
        if (isStreamManifest(media.url)) {
            sendToVideoEngine(media.url, media.referer, media.origin, media.userAgent,
                    !TextUtils.isEmpty(media.title) ? media.title : currentPageTitle);
            return;
        }
        String[] choices = {
                activity.getString(R.string.browser_dl_direct),
                activity.getString(R.string.browser_dl_engine)
        };
        new AlertDialog.Builder(activity)
                .setTitle(mediaTag(media.url) + DownloadEngine.shorten(media.url, 56))
                .setItems(choices, (dialog, which) -> {
                    if (which == 0) {
                        handleDownload(media.url,
                                !TextUtils.isEmpty(media.userAgent) ? media.userAgent : activeUserAgent(),
                                null, null, -1L, media.referer);
                    } else {
                        sendToVideoEngine(media.url, media.referer, media.origin, media.userAgent,
                                !TextUtils.isEmpty(media.title) ? media.title : currentPageTitle);
                    }
                })
                .show();
    }

    private void onMediaFabClick() {
        String pageUrl = webView.getUrl();
        if (mediaLinks.isEmpty()) {
            if (!TextUtils.isEmpty(pageUrl)) {
                sendToVideoEngine(pageUrl, pageUrl, null, activeUserAgent(), currentPageTitle);
            }
        } else {
            showMediaChooser();
        }
    }

    private static String mediaTag(String url) {
        String low = url.toLowerCase(Locale.ROOT);
        if (low.contains(".m3u8")) {
            return "[HLS] ";
        }
        if (low.contains(".mpd")) {
            return "[DASH] ";
        }
        if (low.contains(".mp4") || low.contains(".m4v") || low.contains(".mov")) {
            return "[MP4] ";
        }
        if (low.contains(".webm")) {
            return "[WEBM] ";
        }
        if (low.contains(".mkv")) {
            return "[MKV] ";
        }
        if (low.contains(".mp3") || low.contains(".m4a") || low.contains(".aac")
                || low.contains(".flac") || low.contains(".ogg") || low.contains(".wav")) {
            return "[SES] ";
        }
        return "[MEDYA] ";
    }

    private void scanMedia(boolean notifyIfNone) {
        if (destroyed) {
            return;
        }
        final int before = mediaLinks.size();
        webView.evaluateJavascript(MEDIA_JS, value -> {
            String raw = decodeJs(value);
            try {
                JSONArray array = new JSONArray(raw);
                for (int i = 0; i < array.length(); i++) {
                    String link = array.optString(i, "");
                    if (!TextUtils.isEmpty(link) && !SEGMENT_EXCLUDE_PATTERN.matcher(link).find()) {
                        addDetectedMedia(link, currentPageUrl, "", activeUserAgent());
                    }
                }
            } catch (JSONException ignored) {
                // Sayfada medya yok.
            }
            updateMediaUi();
            if (notifyIfNone) {
                if (mediaLinks.size() > before || !mediaLinks.isEmpty()) {
                    showMediaChooser();
                } else {
                    toast(activity.getString(R.string.browser_scan_none));
                }
            }
        });
    }

    private void showMediaChooser() {
        String pageUrl = webView.getUrl();
        boolean hasPage = !TextUtils.isEmpty(pageUrl);
        int offset = hasPage ? 1 : 0;
        String[] labels = new String[mediaLinks.size() + offset];
        if (hasPage) {
            labels[0] = activity.getString(R.string.browser_choose_page_option);
        }
        for (int i = 0; i < mediaLinks.size(); i++) {
            DetectedMedia item = mediaLinks.get(i);
            labels[i + offset] = mediaTag(item.url) + DownloadEngine.shorten(item.url, 80);
        }
        new AlertDialog.Builder(activity)
                .setTitle(R.string.browser_choose_media)
                .setItems(labels, (dialog, which) -> {
                    if (hasPage && which == 0) {
                        sendToVideoEngine(pageUrl, pageUrl, null, activeUserAgent(), currentPageTitle);
                    } else {
                        openDetectedMediaAction(mediaLinks.get(which - offset));
                    }
                })
                .show();
    }

    private void handleDownload(String url, String userAgent,
                                String contentDisposition, String mimeType, long contentLength) {
        handleDownload(url, userAgent, contentDisposition, mimeType, contentLength, currentPageUrl);
    }

    private void handleDownload(String url, String userAgent,
                                String contentDisposition, String mimeType,
                                long contentLength, String referer) {
        if (TextUtils.isEmpty(url)) {
            return;
        }
        String lower = url.toLowerCase(Locale.ROOT);
        if (lower.startsWith("blob:") || lower.startsWith("data:")) {
            toast(activity.getString(R.string.browser_blob));
            return;
        }
        if (lower.contains(".m3u8") || lower.contains(".mpd")
                || "application/vnd.apple.mpegurl".equalsIgnoreCase(mimeType)
                || "application/dash+xml".equalsIgnoreCase(mimeType)) {
            sendToVideoEngine(url, referer, "", userAgent, currentPageTitle);
            return;
        }
        if (!lower.startsWith("http")) {
            toast(activity.getString(R.string.browser_page_error));
            return;
        }

        String guessedName = URLUtil.guessFileName(url, contentDisposition, mimeType);
        EditText nameInput = new EditText(activity);
        nameInput.setText(guessedName);
        nameInput.setSingleLine(true);

        LinearLayout box = new LinearLayout(activity);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(18);
        box.setPadding(pad, dp(10), pad, dp(4));

        TextView info = new TextView(activity);
        StringBuilder meta = new StringBuilder(activity.getString(R.string.browser_dl_folder_hint));
        if (contentLength > 0) {
            meta.append(" · ").append(Formatter.formatShortFileSize(activity, contentLength));
        }
        if (!TextUtils.isEmpty(mimeType)) {
            meta.append(" · ").append(mimeType);
        }
        info.setText(meta.toString());
        info.setTextSize(12f);
        info.setPadding(0, 0, 0, dp(8));

        box.addView(info);
        box.addView(nameInput);

        new AlertDialog.Builder(activity)
                .setTitle(R.string.browser_dl_confirm_title)
                .setView(box)
                .setPositiveButton(R.string.download, (dialog, which) -> {
                    String customName = nameInput.getText() == null
                            ? "" : nameInput.getText().toString().trim();
                    String safeName = sanitizeDirectName(
                            TextUtils.isEmpty(customName) ? guessedName : customName);
                    enqueueSystemDownload(url, safeName, userAgent, mimeType, referer);
                })
                .setNeutralButton(R.string.browser_dl_engine, (dialog, which) ->
                        sendToVideoEngine(url, referer, "", userAgent, currentPageTitle))
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void enqueueSystemDownload(String url, String fileName, String userAgent,
                                       String mimeType, String referer) {
        try {
            DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url));
            if (!TextUtils.isEmpty(mimeType)) {
                request.setMimeType(mimeType);
            }
            if (!TextUtils.isEmpty(userAgent)) {
                request.addRequestHeader("User-Agent", userAgent);
            }
            if (!TextUtils.isEmpty(referer)) {
                request.addRequestHeader("Referer", referer);
            }
            String cookie = CookieManager.getInstance().getCookie(url);
            if (!TextUtils.isEmpty(cookie)) {
                request.addRequestHeader("Cookie", cookie);
            }
            request.setTitle(fileName);
            request.setDescription("Chester Download Manager");
            request.setNotificationVisibility(
                    DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            request.setDestinationInExternalPublicDir(
                    Environment.DIRECTORY_DOWNLOADS, "Crow/" + fileName);

            DownloadManager manager =
                    (DownloadManager) activity.getSystemService(Context.DOWNLOAD_SERVICE);
            if (manager == null) {
                sendToVideoEngine(url, referer, "", userAgent, currentPageTitle);
                return;
            }
            manager.enqueue(request);
            toast(activity.getString(R.string.browser_download_started));
        } catch (Exception e) {
            sendToVideoEngine(url, referer, "", userAgent, currentPageTitle);
        }
    }

    private static String sanitizeDirectName(String name) {
        String clean = name.replaceAll("[\\\\/:*?\"<>|\\r\\n\\t]+", "_").trim();
        return clean.isEmpty() ? "dosya" : clean;
    }

    private static String decodeJs(String value) {
        if (value == null) {
            return "";
        }
        String text = value.trim();
        if (text.length() >= 2 && text.startsWith("\"") && text.endsWith("\"")) {
            try {
                return new JSONArray("[" + text + "]").getString(0);
            } catch (JSONException e) {
                return text;
            }
        }
        return text;
    }

    private void hideKeyboard() {
        InputMethodManager manager =
                (InputMethodManager) activity.getSystemService(Context.INPUT_METHOD_SERVICE);
        View focus = activity.getCurrentFocus();
        if (manager != null && focus != null) {
            manager.hideSoftInputFromWindow(focus.getWindowToken(), 0);
        }
    }

    private int dp(int value) {
        return Math.round(value * activity.getResources().getDisplayMetrics().density);
    }

    private void toast(String message) {
        Toast.makeText(activity, message, Toast.LENGTH_SHORT).show();
    }

    public void destroy() {
        destroyed = true;
        try {
            webView.stopLoading();
            webView.loadUrl("about:blank");
            webView.removeAllViews();
            webView.destroy();
        } catch (Exception ignored) {
            // WebView zaten yok edilmiş olabilir.
        }
    }
}
