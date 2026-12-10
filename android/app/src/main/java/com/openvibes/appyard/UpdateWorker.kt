package com.openvibes.appyard

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/** Looks for new versions in the background and says so once. */
class UpdateWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val session = Session(applicationContext)
        val api = session.api() ?: return Result.success()
        val apps = try {
            api.apps()
        } catch (e: ApiException) {
            return if (e.code == 0 && runAttemptCount < 2) Result.retry() else Result.success()
        }
        val have = InstalledApps.read(applicationContext, apps.map { it.pkg })
        val ups = pendingUpdates(apps, have, session.beta, Build.VERSION.SDK_INT)
        val now = ups.map { (a, v) -> "${a.pkg}:${v.code}" }.toSet()
        if (session.notify && (now - session.announced).isNotEmpty()) Notices.updates(applicationContext, ups)
        if (ups.isEmpty()) Notices.clear(applicationContext)
        session.announced = now
        return Result.success()
    }

    companion object {
        private const val NAME = "updates"

        fun schedule(context: Context, minutes: Int, replace: Boolean = false) {
            val work = PeriodicWorkRequestBuilder<UpdateWorker>(minutes.coerceAtLeast(15).toLong(), TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                NAME, if (replace) ExistingPeriodicWorkPolicy.UPDATE else ExistingPeriodicWorkPolicy.KEEP, work
            )
        }

        /** Debug builds: one check in a few seconds, as if nothing had been announced yet. */
        fun testSoon(context: Context) {
            Session(context).announced = emptySet()
            WorkManager.getInstance(context).enqueue(OneTimeWorkRequestBuilder<UpdateWorker>().setInitialDelay(6, TimeUnit.SECONDS).build())
        }

        fun cancel(context: Context) = WorkManager.getInstance(context).cancelUniqueWork(NAME)
    }
}

object Notices {
    private const val CHANNEL = "updates"
    private const val ID = 1

    fun allowed(context: Context) = Build.VERSION.SDK_INT < 33 ||
        ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    fun updates(context: Context, ups: List<Pair<StoreApp, Version>>) {
        if (!allowed(context)) return
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "App updates", NotificationManager.IMPORTANCE_DEFAULT))
        val open = PendingIntent.getActivity(
            context, 0, Intent(context, MainActivity::class.java).putExtra("open", "updates").addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val title = if (ups.size == 1) "${ups[0].first.label} ${ups[0].second.name} is ready" else "${ups.size} app updates are ready"
        val text = if (ups.size == 1) firstLine(ups[0].second.notes).ifEmpty { "Tap to update" }
        else ups.joinToString { "${it.first.label} ${it.second.name}" }
        nm.notify(
            ID, NotificationCompat.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_notify).setColor(0xFFE5398A.toInt())
                .setContentTitle(title).setContentText(text).setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setContentIntent(open).setAutoCancel(true).build()
        )
    }

    fun clear(context: Context) = context.getSystemService(NotificationManager::class.java).cancel(ID)
}
