"""Run by the build (after `npx cap add android`) to give the generated Android project Exa's permissions, version and colours.
Permissions and version are required (the build stops if they cannot be set); colours are cosmetic (a warning only)."""
import json, os, re, sys

pkg = json.load(open("package.json"))
version = pkg["version"]
run = int(os.environ.get("GITHUB_RUN_NUMBER", "1"))

# 1. permissions
mf = "android/app/src/main/AndroidManifest.xml"
s = open(mf, encoding="utf-8").read()
perms = ["RECORD_AUDIO", "MODIFY_AUDIO_SETTINGS", "CAMERA", "POST_NOTIFICATIONS", "ACCESS_NETWORK_STATE", "REQUEST_INSTALL_PACKAGES"]
add = ""
for p in perms:
    if f"android.permission.{p}" not in s:
        add += f'    <uses-permission android:name="android.permission.{p}" />\n'
for f in ("android.hardware.camera", "android.hardware.microphone"):
    if f in s:
        continue
    add += f'    <uses-feature android:name="{f}" android:required="false" />\n'
if "</manifest>" not in s:
    sys.exit("AndroidManifest.xml has no </manifest>")
s = s.replace("</manifest>", add + "</manifest>", 1)
open(mf, "w", encoding="utf-8").write(s)
assert "RECORD_AUDIO" in open(mf, encoding="utf-8").read()
print("permissions set:", perms)

# 1b. the link Supabase sends the sign-in code to (com.openwist.exa://auth), so Google/GitHub sign-in can return from the phone's browser
s = open(mf, encoding="utf-8").read()
if 'android:scheme="com.openwist.exa"' not in s:
    flt = ('        <intent-filter>\n'
           '            <action android:name="android.intent.action.VIEW" />\n'
           '            <category android:name="android.intent.category.DEFAULT" />\n'
           '            <category android:name="android.intent.category.BROWSABLE" />\n'
           '            <data android:scheme="com.openwist.exa" android:host="auth" />\n'
           '        </intent-filter>\n')
    i = s.find("</activity>")
    if i < 0:
        sys.exit("AndroidManifest.xml has no </activity>")
    s = s[:i] + flt + "        " + s[i:]
    open(mf, "w", encoding="utf-8").write(s)
assert 'android:scheme="com.openwist.exa"' in open(mf, encoding="utf-8").read()
print("sign-in return link set")

# 1b2. updates: the app downloads the new Exa.apk into its own cache and hands it to Android's installer through its own FileProvider
s = open(mf, encoding="utf-8").read()
if "exa.updates" not in s:
    prov = ('        <provider android:name="androidx.core.content.FileProvider" android:authorities="${applicationId}.exa.updates" '
            'android:exported="false" android:grantUriPermissions="true">\n'
            '            <meta-data android:name="android.support.FILE_PROVIDER_PATHS" android:resource="@xml/exa_update_paths" />\n'
            '        </provider>\n')
    i = s.find("</application>")
    if i < 0:
        sys.exit("AndroidManifest.xml has no </application>")
    s = s[:i] + prov + "    " + s[i:]
    open(mf, "w", encoding="utf-8").write(s)
os.makedirs("android/app/src/main/res/xml", exist_ok=True)
open("android/app/src/main/res/xml/exa_update_paths.xml", "w", encoding="utf-8").write('<?xml version="1.0" encoding="utf-8"?>\n<paths><cache-path name="updates" path="updates/" /></paths>\n')
assert "exa.updates" in open(mf, encoding="utf-8").read()
print("update installer provider set")

# 1c. when the sign-in comes back through com.openwist.exa://auth?code=..., load Exa's page with that code so the app finishes signing in
import glob
mains = glob.glob("android/app/src/main/java/**/MainActivity.java", recursive=True)
if len(mains) != 1:
    sys.exit("expected one MainActivity.java, found %d" % len(mains))
open(mains[0], "w", encoding="utf-8").write('''package com.openwist.exa;

import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.webkit.JavascriptInterface;
import androidx.core.content.FileProvider;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.webkit.WebView;
import android.webkit.WebSettings;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private static final String HOME = "https://exa.openwist.com/new";
    private ConnectivityManager cm;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private boolean retrying = false;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
        final Intent first = getIntent();
        final boolean offline = !online();
        applyCacheMode(offline);
        if (getBridge() != null && getBridge().getWebView() != null) {
            getBridge().getWebView().post(() -> {
                // no connection: open Exa from what this phone already saved, instead of the browser's "web page not available"
                if (first != null && first.getData() != null) signInReturn(first);
                else if (offline) getBridge().getWebView().loadUrl(HOME);
            });
        }
        try { getBridge().getWebView().addJavascriptInterface(new Updater(), "ExaUpdater"); } catch (Exception ignored) { }
        watchNetwork();
        keepTrying();
    }

    // In-app updates. The page (exa-appupdate.js) calls ExaUpdater.install(url); only Openwist's own addresses are accepted.
    // The file is downloaded into the app's cache and Android's installer is opened: because every build is signed with the
    // same key, Android treats it as an update of this app and asks the person for one tap.
    private class Updater {
        private volatile boolean busy = false;

        private void tell(final String state, final int pct, final String msg) {
            runOnUiThread(() -> {
                try {
                    String js = "window.__exaUpdate&&window.__exaUpdate(" + org.json.JSONObject.quote(state) + "," + pct + "," + org.json.JSONObject.quote(msg == null ? "" : msg) + ")";
                    getBridge().getWebView().evaluateJavascript(js, null);
                } catch (Exception ignored) { }
            });
        }

        private boolean allowed(String u) {
            try {
                URL x = new URL(u);
                String h = x.getHost().toLowerCase();
                return "https".equals(x.getProtocol()) && (h.equals("openwist.com") || h.endsWith(".openwist.com"));
            } catch (Exception e) { return false; }
        }

        @JavascriptInterface
        public boolean canInstall() { return Build.VERSION.SDK_INT < 26 || getPackageManager().canRequestPackageInstalls(); }

        @JavascriptInterface
        public void install(final String url) {
            if (!allowed(url)) { tell("error", 0, "That update address is not allowed."); return; }
            if (!canInstall()) {
                tell("permission", 0, "Allow Exa to install updates, then come back and tap Install again.");
                try {
                    Intent i = new Intent("android.settings.MANAGE_UNKNOWN_APP_SOURCES", Uri.parse("package:" + getPackageName()));
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(i);
                } catch (Exception ignored) { }
                return;
            }
            if (busy) return;
            busy = true;
            new Thread(() -> {
                HttpURLConnection c = null;
                try {
                    File dir = new File(getCacheDir(), "updates");
                    if (!dir.exists()) dir.mkdirs();
                    File out = new File(dir, "Exa.apk");
                    if (out.exists()) out.delete();
                    c = (HttpURLConnection) new URL(url).openConnection();
                    c.setInstanceFollowRedirects(true);
                    c.setConnectTimeout(20000);
                    c.setReadTimeout(30000);
                    int code = c.getResponseCode();
                    if (code != 200) { tell("error", 0, "The download did not start (error " + code + "). Try again in a moment."); return; }
                    long total = c.getContentLength();
                    long got = 0; int last = -1;
                    try (InputStream in = c.getInputStream(); OutputStream o = new FileOutputStream(out)) {
                        byte[] buf = new byte[32768]; int n;
                        while ((n = in.read(buf)) > 0) {
                            o.write(buf, 0, n); got += n;
                            int pct = total > 0 ? (int) (got * 100 / total) : 0;
                            if (pct != last) { last = pct; tell("downloading", pct, ""); }
                        }
                    }
                    if (got < 100000) { tell("error", 0, "The downloaded file is incomplete. Try again."); return; }
                    Uri uri = FileProvider.getUriForFile(MainActivity.this, getPackageName() + ".exa.updates", out);
                    Intent i = new Intent(Intent.ACTION_VIEW);
                    i.setDataAndType(uri, "application/vnd.android.package-archive");
                    i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                    tell("installing", 100, "");
                    startActivity(i);
                } catch (Exception e) {
                    tell("error", 0, "The update could not be downloaded. Check your connection and try again.");
                } finally {
                    if (c != null) c.disconnect();
                    busy = false;
                }
            }).start();
        }
    }

    @Override
    public void onResume() {
        super.onResume();
        keepTrying();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        signInReturn(intent);
    }

    private boolean online() {
        try {
            NetworkCapabilities nc = cm.getNetworkCapabilities(cm.getActiveNetwork());
            return nc != null && nc.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET);
        } catch (Exception e) {
            return true;
        }
    }

    // offline: the web view may use what it saved even when it is old; online: normal rules
    private void applyCacheMode(boolean offline) {
        try {
            getBridge().getWebView().getSettings().setCacheMode(offline ? WebSettings.LOAD_CACHE_ELSE_NETWORK : WebSettings.LOAD_DEFAULT);
        } catch (Exception ignored) { }
    }

    private void watchNetwork() {
        if (Build.VERSION.SDK_INT < 24) return;
        try {
            cm.registerDefaultNetworkCallback(new ConnectivityManager.NetworkCallback() {
                @Override public void onAvailable(Network n) { runOnUiThread(() -> { applyCacheMode(false); keepTrying(); }); }
                @Override public void onLost(Network n) { runOnUiThread(() -> { applyCacheMode(true); keepTrying(); }); }
            });
        } catch (Exception ignored) { }
    }

    // The page itself reconnects when it is already open (see exa-cloud.js). This covers the case where the page never
    // opened at all (no connection at start): the web view shows its own error page, so Exa tries again in the
    // background, quickly at first and then calmer, until the real page is there.
    private boolean pageMissing() {
        try {
            WebView wv = getBridge().getWebView();
            String u = wv.getUrl();
            return u == null || u.startsWith("chrome-error") || u.equals("about:blank") || u.startsWith("data:");
        } catch (Exception e) {
            return false;
        }
    }

    private void keepTrying() {
        if (retrying || !pageMissing()) return;
        retrying = true;
        final int[] step = {0};
        final long[] waits = {2000, 3000, 5000, 8000, 13000, 20000};
        handler.postDelayed(new Runnable() {
            @Override public void run() {
                if (!pageMissing()) { retrying = false; return; }
                if (online()) {
                    try { applyCacheMode(false); getBridge().getWebView().loadUrl(HOME); } catch (Exception ignored) { }
                }
                handler.postDelayed(this, waits[Math.min(step[0]++, waits.length - 1)]);
            }
        }, 1500);
    }

    private void signInReturn(Intent intent) {
        Uri u = intent == null ? null : intent.getData();
        if (u == null || !"com.openwist.exa".equals(u.getScheme()) || !"auth".equals(u.getHost())) return;
        String q = u.getEncodedQuery();
        getBridge().getWebView().loadUrl(q == null || q.isEmpty() ? HOME : HOME + "?" + q);
    }
}
''')
assert "signInReturn" in open(mains[0], encoding="utf-8").read()
print("sign-in return handler written")

# 1d. push notifications: Firebase needs the app's google-services.json (from the Firebase console) inside the Android app folder
import shutil
if os.path.exists("google-services.json"):
    shutil.copy("google-services.json", "android/app/google-services.json")
    print("google-services.json copied: push notifications are built in")
else:
    print("NOTE: no google-services.json in the repository, so this build has no push notifications")

# 2. version
bg = "android/app/build.gradle"
g = open(bg, encoding="utf-8").read()
g2 = re.sub(r"versionCode\s+\d+", f"versionCode {run}", g, count=1)
g2 = re.sub(r'versionName\s+"[^"]*"', f'versionName "{version}"', g2, count=1)
if g2 == g and f'versionName "{version}"' not in g:
    sys.exit("could not set the version in app/build.gradle")
open(bg, "w", encoding="utf-8").write(g2)
print("version", version, "build", run)

# 2a. signing: every build must be signed with the same key, otherwise Android refuses to update the installed app
# ("App not installed as package conflicts with an existing package"). The key comes from repository secrets, never from the code.
if os.environ.get("EXA_KS_PATH"):
    g = open(bg, encoding="utf-8").read()
    if "signingConfigs" not in g:
        sc = ('    signingConfigs {\n        release {\n            storeFile file(System.getenv("EXA_KS_PATH"))\n'
              '            storePassword System.getenv("EXA_KS_PASS")\n            keyAlias System.getenv("EXA_KEY_ALIAS")\n'
              '            keyPassword System.getenv("EXA_KEY_PASS")\n        }\n    }\n')
        g, n1 = re.subn(r"(\nandroid\s*\{\n)", lambda m: m.group(1) + sc, g, count=1)
        g, n2 = re.subn(r"(buildTypes\s*\{\s*release\s*\{\n)", lambda m: m.group(1) + "            signingConfig signingConfigs.release\n", g, count=1)
        if n1 != 1 or n2 != 1:
            sys.exit("could not add the signing key to app/build.gradle")
        open(bg, "w", encoding="utf-8").write(g)
    print("release signing configured")
else:
    print("NOTE: EXA_KS_PATH not set; this build is not signed with the Exa key")

# 2b. the user agent the site sees (About and the update check read it), kept in step with the version
cc = "capacitor.config.json"
cfg = json.load(open(cc, encoding="utf-8"))
cfg.setdefault("android", {})["appendUserAgent"] = "ExaAndroid/" + version
json.dump(cfg, open(cc, "w", encoding="utf-8"), indent=2)
print("user agent ExaAndroid/" + version)

# 3. dark status bar and navigation bar (cosmetic)
try:
    st = "android/app/src/main/res/values/styles.xml"
    x = open(st, encoding="utf-8").read()
    items = ('        <item name="android:statusBarColor">#262624</item>\n'
             '        <item name="android:navigationBarColor">#262624</item>\n'
             '        <item name="android:windowLightStatusBar">false</item>\n')
    m = re.search(r'(<style name="AppTheme\.NoActionBar"[^>]*>)', x)
    if not m:
        raise RuntimeError("AppTheme.NoActionBar not found")
    x = x[:m.end()] + "\n" + items + x[m.end():]
    open(st, "w", encoding="utf-8").write(x)
    print("bar colours set")
except Exception as e:
    print("WARNING: colours not set:", e)
