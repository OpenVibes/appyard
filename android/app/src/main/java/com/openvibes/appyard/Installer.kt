package com.openvibes.appyard

import android.app.Activity
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.IntentSender
import android.content.pm.PackageInstaller
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import java.io.IOException
import java.io.OutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.ConcurrentHashMap

sealed interface Outcome {
    data object Done : Outcome
    data object Cancelled : Outcome
    data class Failed(val why: String) : Outcome
}

/** Installs, removes and downloads APKs. Android asks the user to confirm when it needs to. */
object Installer {
    private const val ACTION = "com.openvibes.appyard.RESULT"

    private class Waiting(val answer: CompletableDeferred<Outcome>, val session: Int?)

    private val waiting = ConcurrentHashMap<String, Waiting>()

    /** Prompts Android wants shown; kept while the app is in the background, where it may not show them. */
    private val prompts = ConcurrentHashMap<String, Intent>()
    private var front: Activity? = null

    /**
     * Downloads the APK into an install session and checks its SHA-256. Nothing on the phone changes yet.
     * Returns the session; throws IOException with a message for the user.
     */
    suspend fun prepare(context: Context, pkg: String, link: Link, onProgress: (Float) -> Unit): Int = withContext(Dispatchers.IO) {
        val installer = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(pkg)
            if (link.size > 0) setSize(link.size)
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        }
        val id = try {
            installer.createSession(params)
        } catch (e: IOException) {
            throw IOException("There isn't enough free space on this phone.")
        } catch (e: IllegalStateException) {
            throw IOException("Android is busy with other installs. Try again in a minute.")
        }
        var ready = false
        try {
            installer.openSession(id).use { session ->
                session.openWrite("base.apk", 0, if (link.size > 0) link.size else -1).use { out ->
                    fetch(link, out, onProgress)
                    session.fsync(out)
                }
            }
            ready = true
            id
        } catch (e: SecurityException) {
            throw IOException("Android didn't allow the install.")
        } finally {
            if (!ready) abandon(context, id)
        }
    }

    /** Installs what [prepare] downloaded and waits for Android's answer. */
    suspend fun commit(context: Context, pkg: String, id: Int): Outcome {
        val answer = expect("install:$pkg", id)
        try {
            withContext(Dispatchers.IO) { context.packageManager.packageInstaller.openSession(id).use { it.commit(sender(context, "install:$pkg", id)) } }
        } catch (e: Exception) {
            waiting.remove("install:$pkg")
            abandon(context, id)
            return Outcome.Failed("Android didn't allow the install.")
        }
        return answer.await()
    }

    suspend fun uninstall(context: Context, pkg: String): Outcome {
        val answer = expect("uninstall:$pkg", null)
        context.packageManager.packageInstaller.uninstall(pkg, sender(context, "uninstall:$pkg", pkg.hashCode()))
        return answer.await()
    }

    fun abandon(context: Context, id: Int) { runCatching { context.packageManager.packageInstaller.abandonSession(id) } }

    /** Gives up on whatever is waiting for this app. */
    fun cancel(context: Context, pkg: String) {
        for (key in listOf("install:$pkg", "uninstall:$pkg")) {
            prompts.remove(key)
            waiting.remove(key)?.let { w -> w.session?.let { abandon(context, it) }; w.answer.complete(Outcome.Cancelled) }
        }
    }

    /** Sessions left behind when the app was closed half-way. */
    fun tidy(context: Context) = context.packageManager.packageInstaller.mySessions.forEach { s ->
        if (waiting.values.none { it.session == s.sessionId }) abandon(context, s.sessionId)
    }

    fun inFront(activity: Activity) {
        front = activity
        for (key in prompts.keys.toList()) prompts.remove(key)?.let { runCatching { activity.startActivity(it) } }
    }

    fun inBack(activity: Activity) { if (front === activity) front = null }

    /** Installs whose session is gone without an answer have been cancelled. */
    fun settle(context: Context) {
        for ((key, w) in waiting) {
            val id = w.session ?: continue
            if (context.packageManager.packageInstaller.getSessionInfo(id) == null && waiting.remove(key, w)) w.answer.complete(Outcome.Cancelled)
        }
    }

    /** Saves the APK in the phone's Downloads folder. */
    suspend fun download(context: Context, fileName: String, link: Link, onProgress: (Float) -> Unit): Outcome = withContext(Dispatchers.IO) {
        val resolver = context.contentResolver
        val values = ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, fileName)
            put(MediaStore.Downloads.MIME_TYPE, "application/vnd.android.package-archive")
            put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
            put(MediaStore.Downloads.IS_PENDING, 1)
        }
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: return@withContext Outcome.Failed("Can't write to Downloads.")
        try {
            (resolver.openOutputStream(uri) ?: throw IOException("Can't write to Downloads.")).use { fetch(link, it, onProgress) }
            resolver.update(uri, ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }, null, null)
            Outcome.Done
        } catch (e: IOException) {
            resolver.delete(uri, null, null)
            Outcome.Failed(e.message ?: "The download was cut off.")
        }
    }

    private suspend fun fetch(link: Link, out: OutputStream, onProgress: (Float) -> Unit) = withContext(Dispatchers.IO) {
        val c = URL(link.url).openConnection() as HttpURLConnection
        c.connectTimeout = 8000
        c.readTimeout = 30000
        try {
            if (c.responseCode != 200) throw IOException("The server answered ${c.responseCode}.")
            val sha = MessageDigest.getInstance("SHA-256")
            val buf = ByteArray(1 shl 16)
            var got = 0L
            c.inputStream.use { input ->
                while (true) {
                    ensureActive()
                    val n = input.read(buf)
                    if (n < 0) break
                    out.write(buf, 0, n)
                    sha.update(buf, 0, n)
                    got += n
                    if (link.size > 0) onProgress(got.toFloat() / link.size)
                }
            }
            val hex = sha.digest().joinToString("") { "%02x".format(it) }
            if (link.sha256.isNotEmpty() && hex != link.sha256) throw IOException("The download arrived damaged. Try again.")
        } finally {
            c.disconnect()
        }
    }

    private fun expect(key: String, session: Int?): CompletableDeferred<Outcome> {
        val answer = CompletableDeferred<Outcome>()
        waiting.put(key, Waiting(answer, session))?.answer?.complete(Outcome.Cancelled)
        return answer
    }

    private fun sender(context: Context, key: String, code: Int): IntentSender {
        val intent = Intent(context, InstallReceiver::class.java).setAction(ACTION).putExtra("key", key)
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0
        return PendingIntent.getBroadcast(context, code, intent, flags).intentSender
    }

    internal fun answer(context: Context, intent: Intent) {
        val key = intent.getStringExtra("key") ?: return
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            @Suppress("DEPRECATION")
            val confirm: Intent? = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java) else intent.getParcelableExtra(Intent.EXTRA_INTENT)
            if (confirm != null && waiting.containsKey(key)) {
                val screen = front
                if (screen != null) screen.startActivity(confirm) else prompts[key] = confirm
            }
            return
        }
        val msg = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE).orEmpty()
        prompts.remove(key)
        waiting.remove(key)?.answer?.complete(
            when (status) {
                PackageInstaller.STATUS_SUCCESS -> Outcome.Done
                PackageInstaller.STATUS_FAILURE_ABORTED -> Outcome.Cancelled
                PackageInstaller.STATUS_FAILURE_STORAGE -> Outcome.Failed("There isn't enough free space on this phone.")
                PackageInstaller.STATUS_FAILURE_INCOMPATIBLE -> Outcome.Failed("This version doesn't work on this phone.")
                PackageInstaller.STATUS_FAILURE_CONFLICT -> Outcome.Failed("The app on this phone is in the way: remove it first.")
                PackageInstaller.STATUS_FAILURE_BLOCKED -> Outcome.Failed("Android blocked the install.")
                else -> Outcome.Failed(msg.ifEmpty { "Android couldn't install it." })
            }
        )
    }
}

class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = Installer.answer(context, intent)
}
