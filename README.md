# Exa for Android (test build)

A thin Android app (Capacitor) that opens Exa at https://exa.openwist.com/ inside the app, with the Exa name, icon and dark splash. Because it loads the live site, every website update reaches the app at once; the app itself changes rarely.

## One-time setup in Supabase (needed for Google and GitHub sign-in in the app)
Supabase dashboard, **Authentication, URL Configuration, Redirect URLs, Add URL**: add exactly `com.openwist.exa://auth` and save. Without it, Supabase refuses to send the sign-in back to the app.
Also upload the website files that go with this app (`exa-auth.js`, `exa-manifest.js`, `exa-install.js` in the latest `fix-5.6.18` / `exa-cloudflare-pages` package) to your site.

## Get the app onto your phone (no Android Studio, no computer build)
1. Create a new GitHub repository (for example `exa-android-application`, public) and upload everything in this folder. Check that `.github/workflows/build-android.yml` exists after uploading (folders starting with a dot are sometimes skipped by the browser uploader).
2. **Actions** tab, **Build Exa for Android**, **Run workflow**. Wait 6 to 12 minutes for a green tick. If it turns red, open the run and send us the error text.
3. Open the finished run, scroll to **Artifacts**, download **Exa-Android**, unzip it on the phone (or computer) to get `Exa.apk`.
   Or make it a release: **Releases, Draft a new release**, new tag `v0.1.0`, Publish. The build then attaches `Exa.apk` to the release and you can download it from the release page on your phone.
4. On the phone, open `Exa.apk`. Android asks to allow installing apps from this source (Chrome or Files); allow it. If Play Protect says the app is unknown, choose **Install anyway**: this test build is signed with a debug key, not a Play Store key.
5. Open **Exa** and sign in.

## What works in this test build
Chat, uploads (files and camera), microphone, long tasks, library, reminders, payments and everything else on the website, in a full-screen app. The Windows install offers and the web "Install Exa" popup are hidden inside the app.

## Known limits (on purpose, for this first build)
- **Google and GitHub sign-in open in the phone's own browser** (Google refuses sign-in from a page embedded in an app), then return to the app signed in. Android's built-in account picker (one tap, no browser sheet) is a later step: it needs a permanent signing key for the app and an Android client in Google Cloud.
- **No push notifications yet.** Reminders still arrive by WhatsApp/email as before. Push (Firebase), a native call screen and offline voice commands are the next steps.
- Offline: the app opens from what the phone saved last time and shows your latest chats for reading (the 10 latest, fewer if large). You can type; sending waits with Retry and Discard. Only a brand-new install with no connection shows the offline page with Try again.
- Debug-signed. Publishing on Google Play needs a release key and a Play developer account (one-time fee, about $25 as far as we know).

## Files
- `scripts/patch-android.py` also registers the `com.openwist.exa://auth` return link.
- `capacitor.config.json`: app id `com.openwist.exa`, name Exa, the address it opens, allowed addresses, the `ExaAndroid/<version>` tag the website uses to recognise the app.
- `www/`: the offline page. `assets/`: icon (adaptive) and splash.
- `scripts/patch-android.py`: sets permissions (microphone, camera, notifications), version, dark bars on the generated project.
- `.github/workflows/build-android.yml`: builds `Exa.apk` on GitHub.

To release an update: raise `version` in `package.json`, then publish a new `v` tag.
