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
) {
    companion object {
        fun of(j: JSONObject) = Version(
            code = j.getLong("code"), name = j.optString("name"), minSdk = j.optInt("min_sdk"), size = j.optLong("size"),
            sha256 = j.optString("sha256"), notes = j.optString("notes"), channel = j.optString("channel", "stable"),
            state = j.optString("state", "live"), created = j.optDouble("created", 0.0), signer = j.optString("signer"),
        )

        fun list(a: JSONArray) = (0 until a.length()).map { of(a.getJSONObject(it)) }
    }
}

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
) {
    companion object {
        fun of(j: JSONObject) = StoreApp(
            pkg = j.getString("package"), label = j.getString("label"), summary = j.optString("summary"),
            description = j.optString("description"), iconSha = if (j.isNull("icon_sha")) null else j.getString("icon_sha"),
            signer = j.optString("signer"), latest = j.optJSONObject("latest")?.let(Version::of),
            latestBeta = j.optJSONObject("latest_beta")?.let(Version::of),
            shots = j.optJSONArray("shots")?.let { a -> (0 until a.length()).map(a::getString) } ?: emptyList(),
        )

        fun list(a: JSONArray) = (0 until a.length()).map { of(a.getJSONObject(it)) }
    }
}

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
    26 -> "8"; 27 -> "8.1"; 28 -> "9"; 29 -> "10"; 30 -> "11"; 31 -> "12"; 32 -> "12L"; 33 -> "13"; 34 -> "14"; 35 -> "15"; 36 -> "16"; 37 -> "17"
    else -> "SDK $sdk"
}

/** Release notes' first line as plain text, for a notification. */
fun firstLine(notes: String): String = notes.lineSequence()
    .map { it.trim().replace(Regex("""^(#{1,4}|[-*])\s+"""), "").replace(Regex("""\[([^]]+)]\([^)]+\)"""), "$1").replace(Regex("""\*\*|`"""), "").trim() }
    .firstOrNull { it.isNotEmpty() }.orEmpty()
