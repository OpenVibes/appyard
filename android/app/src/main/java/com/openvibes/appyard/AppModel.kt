package com.openvibes.appyard

import android.app.Application
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import java.io.IOException

enum class Tab { Store, Updates, Settings }

/** What's happening to an app right now. A null progress means waiting (for Android or the user). */
data class Work(val label: String, val progress: Float?)

/** A version that can only go on after the installed app is removed; the user decides. */
data class Replace(val app: StoreApp, val version: Version, val installed: Installed)

class AppModel(private val app: Application) : AndroidViewModel(app) {
    val session = Session(app)
    val sdk = Build.VERSION.SDK_INT

    var signedIn by mutableStateOf(session.api() != null)
    var apps by mutableStateOf<List<StoreApp>?>(null)
    var installed by mutableStateOf<Map<String, Installed>>(emptyMap())
    var loading by mutableStateOf(false)
    var error by mutableStateOf<String?>(null)
    var tab by mutableStateOf(Tab.Store)
    var open by mutableStateOf<String?>(null)
    val versions = mutableStateMapOf<String, List<Version>>()
    val work = mutableStateMapOf<String, Work>()
    var replace by mutableStateOf<Replace?>(null)
    var askPermission by mutableStateOf(false)
    var message by mutableStateOf<String?>(null)
    var updatingAll by mutableStateOf(false)
    private val running = HashMap<String, Job>()

    init { Installer.tidy(app) }

    var beta by mutableStateOf(session.beta)
        private set

    val updates get() = pendingUpdates(apps.orEmpty(), installed, beta, sdk)

    fun status(a: StoreApp) = statusOf(a, installed[a.pkg], beta, sdk)

    // ---------------------------------------------------------------- account

    fun signIn(server: String, email: String, password: String, done: (String?) -> Unit) = viewModelScope.launch {
        val url = tidyServer(server)
        try {
            val (token, who) = Api(url, null).login(email.trim(), password, "${Build.MANUFACTURER} ${Build.MODEL}".trim())
            session.server = url
            session.email = who
            session.token = token
            signedIn = true
            UpdateWorker.schedule(app, session.interval)
            refresh()
            done(null)
        } catch (e: ApiException) {
            done(e.message)
        }
    }

    fun signOut(why: String? = null) {
        val api = session.api()
        session.signOut()
        UpdateWorker.cancel(app)
        Notices.clear(app)
        signedIn = false
        apps = null
        open = null
        tab = Tab.Store
        versions.clear()
        message = why
        if (why == null && api != null) viewModelScope.launch { runCatching { api.logout() } }
    }

    private fun failed(e: ApiException) {
        if (e.code == 401) signOut("You've been signed out. Sign in again.") else error = e.message
    }

    // ---------------------------------------------------------------- reading

    fun refresh() = viewModelScope.launch {
        val api = session.api() ?: return@launch
        loading = true
        try {
            apps = api.apps()
            error = null
            rescan()
            session.announced = updates.map { (a, v) -> "${a.pkg}:${v.code}" }.toSet()
            Notices.clear(app)
        } catch (e: ApiException) {
            failed(e)
        } finally {
            loading = false
        }
    }

    /** Looks again at what's on the phone. */
    fun rescan() {
        installed = InstalledApps.read(app, apps.orEmpty().map { it.pkg })
    }

    fun show(pkg: String) {
        open = pkg
        loadVersions(pkg)
    }

    fun loadVersions(pkg: String) = viewModelScope.launch {
        val api = session.api() ?: return@launch
        try {
            versions[pkg] = api.versions(pkg)
        } catch (e: ApiException) {
            failed(e)
        }
    }

    // ---------------------------------------------------------------- installing

    private fun mayInstall(): Boolean = app.packageManager.canRequestPackageInstalls().also { if (!it) askPermission = true }

    fun permissionSettings() = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${app.packageName}"))

    fun install(a: StoreApp, v: Version) {
        if (a.pkg in work || !mayInstall()) return
        if (v.minSdk > sdk) { message = "${a.label} ${v.name} needs Android ${androidName(v.minSdk)}."; return }
        val have = installed[a.pkg]
        if (have != null && needsUninstall(a, v, have)) {
            if (a.pkg == app.packageName) message = "AppYard can't replace itself with an older version." else replace = Replace(a, v, have)
            return
        }
        start(a, v)
    }

    private fun start(a: StoreApp, v: Version, removeFirst: Boolean = false): Job =
        viewModelScope.launch { doInstall(a, v, removeFirst) }.also { running[a.pkg] = it }

    /** Downloads and checks the APK first; only then is an old copy removed, when it has to be. */
    private suspend fun doInstall(a: StoreApp, v: Version, removeFirst: Boolean) {
        val api = session.api() ?: return
        work[a.pkg] = Work("Starting", null)
        var id: Int? = null
        try {
            id = Installer.prepare(app, a.pkg, api.link(a.pkg, v.code)) { p -> work[a.pkg] = Work("Downloading", p) }
            if (removeFirst) {
                work[a.pkg] = Work("Removing", null)
                val gone = Installer.uninstall(app, a.pkg)
                rescan()
                if (gone !is Outcome.Done) {
                    if (gone is Outcome.Failed) message = "${a.label}: ${gone.why}"
                    return
                }
            }
            work[a.pkg] = Work("Installing", null)
            val session = id
            id = null  // Android owns it from here
            val r = Installer.commit(app, a.pkg, session)
            if (r is Outcome.Failed) message = "${a.label}: ${r.why}"
        } catch (e: ApiException) {
            failed(e)
        } catch (e: IOException) {
            message = "${a.label}: ${e.message ?: "the download was cut off."}"
        } finally {
            id?.let { Installer.abandon(app, it) }
            rescan()
            work.remove(a.pkg)
            running.remove(a.pkg)
        }
    }

    fun confirmReplace(r: Replace) {
        replace = null
        if (r.app.pkg !in work) start(r.app, r.version, removeFirst = true)
    }

    /** Stops an install that's downloading or waiting. */
    fun stop(pkg: String) {
        Installer.cancel(app, pkg)
        running[pkg]?.cancel()
    }

    /** The app is on screen again. */
    fun resumed() {
        rescan()
        viewModelScope.launch { kotlinx.coroutines.delay(1500); Installer.settle(app) }
    }

    fun updateAll() {
        if (updatingAll || !mayInstall()) return
        updatingAll = true
        viewModelScope.launch {
            // AppYard goes last: updating it closes it.
            for ((a, v) in updates.sortedBy { it.first.pkg == app.packageName }) if (a.pkg !in work) start(a, v).join()
            updatingAll = false
        }
    }

    fun uninstall(a: StoreApp) = viewModelScope.launch {
        work[a.pkg] = Work("Removing", null)
        val r = Installer.uninstall(app, a.pkg)
        work.remove(a.pkg)
        rescan()
        if (r is Outcome.Failed) message = "${a.label}: ${r.why}"
    }

    fun download(a: StoreApp, v: Version) = viewModelScope.launch {
        val api = session.api() ?: return@launch
        val key = "dl:${a.pkg}:${v.code}"
        if (key in work) return@launch
        work[key] = Work("Downloading", null)
        try {
            val name = a.label.filter { it.isLetterOrDigit() || it in "-_" }.ifEmpty { a.pkg } + "-" + v.name + ".apk"
            val r = Installer.download(app, name, api.link(a.pkg, v.code)) { p -> work[key] = Work("Downloading", p) }
            message = if (r is Outcome.Failed) r.why else "Saved $name in Downloads"
        } catch (e: ApiException) {
            failed(e)
        } finally {
            work.remove(key)
        }
    }

    fun launchApp(pkg: String): Boolean {
        val i = app.packageManager.getLaunchIntentForPackage(pkg) ?: return false
        app.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return true
    }

    fun canLaunch(pkg: String) = pkg != app.packageName && app.packageManager.getLaunchIntentForPackage(pkg) != null

    // ---------------------------------------------------------------- settings

    fun setBetaVersions(on: Boolean) {
        session.beta = on
        beta = on
    }

    fun setInterval(minutes: Int) {
        session.interval = minutes
        UpdateWorker.schedule(app, minutes, replace = true)
    }
}
