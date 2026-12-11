package com.openvibes.appyard

import org.json.JSONArray
import org.json.JSONObject

data class Version(
    val code: Long,
    val name: String,
    val minSdk: Int,
    val size: Long,
    val sha256: String,
    val notes: String,
    val channel: String,
    val state: String,
    val created: Double,
    /** SHA-256 of the key this version is signed with. */
    val signer: String = "",
    /** What the version can ask for, e.g. "android.permission.INTERNET"; null when the server hasn't read it. */
    val permissions: List<String>? = null,
) {
    companion object {
        fun of(j: JSONObject) = Version(
            code = j.getLong("code"), name = j.optString("name"), minSdk = j.optInt("min_sdk"), size = j.optLong("size"),
            sha256 = j.optString("sha256"), notes = j.optString("notes"), channel = j.optString("channel", "stable"),
            state = j.optString("state", "live"), created = j.optDouble("created", 0.0), signer = j.optString("signer"), permissions = j.optJSONArray("permissions")?.strings(),
        )

        fun list(a: JSONArray) = (0 until a.length()).map { of(a.getJSONObject(it)) }
    }
}

private fun JSONArray.strings() = (0 until length()).map(::getString)

data class StoreApp(
    val pkg: String,
    val label: String,
    val summary: String,
    val description: String,
    val iconSha: String?,
    val signer: String,
    val latest: Version?,
    val latestBeta: Version?,
    val shots: List<String>,
    val developer: String = "",
    val category: String = "",
    val bannerSha: String? = null,
    val featured: Boolean = false,
    /** The icon's main colour, "#rrggbb". */
    val accent: String = "",
    val stars: Double = 0.0,
    val ratings: Int = 0,
    val downloads: Int = 0,
    val trend: Double = 0.0,
    val site: String = "",
    val repo: String = "",
) {
    /** The version people see on the store's shelves. */
    val newest get() = latest ?: latestBeta

    companion object {
        fun of(j: JSONObject) = StoreApp(
            pkg = j.getString("package"), label = j.getString("label"), summary = j.optString("summary"),
            description = j.optString("description"), iconSha = if (j.isNull("icon_sha")) null else j.getString("icon_sha"),
            signer = j.optString("signer"), latest = j.optJSONObject("latest")?.let(Version::of),
            latestBeta = j.optJSONObject("latest_beta")?.let(Version::of),
            shots = j.optJSONArray("shots")?.strings() ?: emptyList(),
            developer = j.optString("developer"), category = j.optString("category"),
            bannerSha = if (j.isNull("banner_sha")) null else j.optString("banner_sha").ifEmpty { null },
            featured = j.optBoolean("featured"), accent = j.optString("accent"),
            stars = j.optJSONObject("rating")?.optDouble("avg", 0.0)?.takeIf { !it.isNaN() } ?: 0.0, ratings = j.optJSONObject("rating")?.optInt("count") ?: 0,
            downloads = j.optInt("downloads"), trend = j.optDouble("trend", 0.0), site = j.optString("site_url"), repo = j.optString("repo_url"),
        )

        fun list(a: JSONArray) = (0 until a.length()).map { of(a.getJSONObject(it)) }
    }
}

data class Review(val name: String, val stars: Int, val text: String, val updated: Double, val mine: Boolean) {
    companion object {
        fun of(j: JSONObject) = Review(j.optString("name", "Someone"), j.getInt("stars"), j.optString("text"), j.optDouble("updated", 0.0), j.optBoolean("mine"))
    }
}

/** What people here think of an app. */
data class Reviews(val avg: Double, val count: Int, val bars: Map<Int, Int>, val all: List<Review>) {
    val mine get() = all.firstOrNull { it.mine }

    companion object {
        fun of(j: JSONObject) = Reviews(
            avg = j.optDouble("avg", 0.0).takeIf { !it.isNaN() } ?: 0.0, count = j.optInt("count"),
            bars = (1..5).associateWith { j.optJSONObject("bars")?.optInt("$it") ?: 0 },
            all = j.optJSONArray("reviews")?.let { a -> (0 until a.length()).map { Review.of(a.getJSONObject(it)) } } ?: emptyList(),
        )
    }
}

// ---------------------------------------------------------------- shelves and charts

enum class Chart(val title: String, val says: String) {
    Trending("Trending", "The last two weeks' downloads and releases."),
    Downloads("Most downloaded", "Every download since the store opened."),
    Rated("Top rated", "By the stars people here gave."),
    New("New builds", "Latest version first.");

    fun of(apps: List<StoreApp>): List<StoreApp> = when (this) {
        Trending -> apps.sortedByDescending { it.trend }
        Downloads -> apps.sortedWith(compareByDescending<StoreApp> { it.downloads }.thenByDescending { it.trend })
        Rated -> apps.filter { it.ratings > 0 }.sortedWith(compareByDescending<StoreApp> { it.stars }.thenByDescending { it.ratings })
        New -> apps.sortedByDescending { it.newest?.created ?: 0.0 }
    }
}

/** The apps for the big cards: the featured ones, then whatever has a banner, newest first. */
fun lead(apps: List<StoreApp>) = Chart.New.of(apps).sortedWith(compareByDescending<StoreApp> { it.featured }.thenByDescending { it.bannerSha != null }).take(6)

/** Categories with their apps, the fullest first. */
fun byCategory(apps: List<StoreApp>): List<Pair<String, List<StoreApp>>> =
    apps.filter { it.category.isNotEmpty() }.groupBy { it.category }.toList().sortedWith(compareByDescending<Pair<String, List<StoreApp>>> { it.second.size }.thenBy { it.first })

/** Every word has to be in the name, the words about it, its maker or its category. */
fun search(apps: List<StoreApp>, q: String): List<StoreApp> {
    val words = q.lowercase().split(Regex("\\s+")).filter { it.isNotEmpty() }
    if (words.isEmpty()) return emptyList()
    return apps.filter { a -> listOf(a.label, a.summary, a.pkg, a.developer, a.category, a.description).joinToString(" ").lowercase().let { t -> words.all { it in t } } }
        .sortedWith(compareByDescending<StoreApp> { it.label.lowercase().startsWith(words[0]) }.thenByDescending { it.trend })
}

/** Others to look at from an app's page: the same maker's, then the same category's, then the rest. */
fun alike(apps: List<StoreApp>, a: StoreApp): List<StoreApp> = Chart.Trending.of(apps).filter { it.pkg != a.pkg }
    .sortedByDescending { (if (a.category.isNotEmpty() && it.category == a.category) 2 else 0) + (if (a.developer.isNotEmpty() && it.developer == a.developer) 1 else 0) }.take(8)

/** What an Android permission means, in a few words. */
fun permissionName(p: String): String {
    val k = p.substringAfterLast('.')
    return PERMISSIONS[k] ?: k.lowercase().replace('_', ' ').replaceFirstChar { it.uppercase() }
}

private val PERMISSIONS = mapOf(
    "INTERNET" to "Full network access", "ACCESS_NETWORK_STATE" to "See network connections", "ACCESS_WIFI_STATE" to "See Wi-Fi connections",
    "POST_NOTIFICATIONS" to "Show notifications", "REQUEST_INSTALL_PACKAGES" to "Ask to install apps", "REQUEST_DELETE_PACKAGES" to "Ask to remove apps",
    "UPDATE_PACKAGES_WITHOUT_USER_ACTION" to "Update the apps it installed", "QUERY_ALL_PACKAGES" to "See which apps are installed",
    "FOREGROUND_SERVICE" to "Keep running in the background", "FOREGROUND_SERVICE_SPECIAL_USE" to "Keep running for a special use",
    "FOREGROUND_SERVICE_DATA_SYNC" to "Sync in the background", "RECEIVE_BOOT_COMPLETED" to "Start when the phone starts", "WAKE_LOCK" to "Keep the phone awake",
    "VIBRATE" to "Vibrate", "CAMERA" to "Take pictures and videos", "RECORD_AUDIO" to "Record sound", "READ_MEDIA_IMAGES" to "Read your pictures",
    "READ_EXTERNAL_STORAGE" to "Read shared storage", "WRITE_EXTERNAL_STORAGE" to "Change shared storage", "PACKAGE_USAGE_STATS" to "See how apps are used",
    "READ_PHONE_STATE" to "Read the phone's state", "ACCESS_FINE_LOCATION" to "Precise location", "ACCESS_COARSE_LOCATION" to "Approximate location",
    "REQUEST_IGNORE_BATTERY_OPTIMIZATIONS" to "Ask to skip battery saving", "USE_BIOMETRIC" to "Use fingerprint or face unlock",
    "ENFORCE_UPDATE_OWNERSHIP" to "Own the updates of apps it installed",
)

/** What's on this phone: the version code, and the SHA-256 of the signing certificate when Android tells us. */
data class Installed(val code: Long, val signer: String?)

/** What the phone can do with a store app. */
sealed interface Status {
    data object NotInstalled : Status
    data object UpToDate : Status
    data class Update(val to: Version) : Status

    /** Installed from elsewhere, ahead of the store. */
    data object Newer : Status

    /** Installed, but signed with another key: Android refuses to update it. */
    data object SignedDifferently : Status

    /** The store has no version to offer right now. */
    data object NotOffered : Status
    data class NeedsAndroid(val sdk: Int) : Status
}

/** The version the store offers this phone. */
fun offered(app: StoreApp, includeBeta: Boolean): Version? =
    listOfNotNull(app.latest, app.latestBeta.takeIf { includeBeta }).maxByOrNull { it.code }

/** The copy on this phone has another key than [version] (or than the app's newest version, without one). */
fun signedDifferently(app: StoreApp, installed: Installed?, version: Version? = null): Boolean {
    val key = version?.signer.orEmpty().ifEmpty { app.signer }
    return installed?.signer != null && key.isNotEmpty() && installed.signer != key
}

fun statusOf(app: StoreApp, installed: Installed?, includeBeta: Boolean, sdk: Int): Status {
    val v = offered(app, includeBeta)
    if (signedDifferently(app, installed, v)) return if (v != null && v.minSdk > sdk) Status.NeedsAndroid(v.minSdk) else Status.SignedDifferently
    if (v == null) return if (installed == null) Status.NotOffered else Status.UpToDate
    if (installed != null && installed.code > v.code) return Status.Newer
    if (installed?.code == v.code) return Status.UpToDate
    if (v.minSdk > sdk) return if (installed == null) Status.NeedsAndroid(v.minSdk) else Status.UpToDate
    return if (installed == null) Status.NotInstalled else Status.Update(v)
}

fun pendingUpdates(apps: List<StoreApp>, installed: Map<String, Installed>, includeBeta: Boolean, sdk: Int): List<Pair<StoreApp, Version>> =
    apps.mapNotNull { a -> (statusOf(a, installed[a.pkg], includeBeta, sdk) as? Status.Update)?.let { a to it.to } }

/** Android won't put an older version, or one signed with another key, over an installed app. */
fun needsUninstall(app: StoreApp, version: Version, installed: Installed?): Boolean =
    installed != null && (version.code < installed.code || signedDifferently(app, installed, version))

/** "box" → "http://box:8860"; a pasted /app/ path or slash is dropped. */
fun tidyServer(raw: String): String {
    var s = raw.trim().trimEnd('/')
    if (!s.contains("://")) s = "http://$s"
    val scheme = s.substringBefore("://")
    val host = s.substringAfter("://").substringBefore('/')
    return "$scheme://" + if (scheme == "http" && !host.substringAfterLast(']').contains(':')) "$host:8860" else host
}

fun bytes(n: Long): String {
    if (n < 1000) return "$n B"
    var v = n.toDouble()
    for (u in listOf("KB", "MB", "GB")) {
        v /= 1000
        if (v < 1000) return (if (v < 10) String.format(java.util.Locale.US, "%.1f", v) else Math.round(v).toString()) + " $u"
    }
    return "${(v / 1000).toInt()} TB"
}

fun androidName(sdk: Int): String = when (sdk) {
    21 -> "5"; 22 -> "5.1"; 23 -> "6"; 24 -> "7"; 25 -> "7.1"; 26 -> "8"; 27 -> "8.1"; 28 -> "9"; 29 -> "10"; 30 -> "11"; 31 -> "12"; 32 -> "12L"; 33 -> "13"; 34 -> "14"; 35 -> "15"; 36 -> "16"; 37 -> "17"
    else -> "SDK $sdk"
}

/** Release notes' first line as plain text, for a notification. */
fun firstLine(notes: String): String = notes.lineSequence()
    .map { it.trim().replace(Regex("""^(#{1,4}|[-*])\s+"""), "").replace(Regex("""\[([^]]+)]\([^)]+\)"""), "$1").replace(Regex("""\*\*|`"""), "").trim() }
    .firstOrNull { it.isNotEmpty() }.orEmpty()
