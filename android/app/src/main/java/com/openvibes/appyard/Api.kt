package com.openvibes.appyard

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import org.json.JSONTokener
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

class ApiException(val code: Int, message: String) : IOException(message)

data class Link(val url: String, val size: Long, val sha256: String)

/** The store server's JSON API. */
class Api(val server: String, private val token: String?) {

    private suspend fun call(method: String, path: String, body: JSONObject? = null): Any = withContext(Dispatchers.IO) {
        val c = try {
            URL("$server/api/v1$path").openConnection() as HttpURLConnection
        } catch (e: Exception) {
            throw ApiException(0, "That server address doesn't look right.")
        }
        try {
            c.requestMethod = method
            c.connectTimeout = 8000
            c.readTimeout = 20000
            c.useCaches = false
            token?.let { c.setRequestProperty("Authorization", "Bearer $it") }
            if (body != null) {
                val data = body.toString().toByteArray()
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json")
                c.setFixedLengthStreamingMode(data.size)
                c.outputStream.use { it.write(data) }
            }
            val code = c.responseCode
            val text = (if (code in 200..299) c.inputStream else c.errorStream)?.use { it.readBytes().decodeToString() }.orEmpty()
            if (code !in 200..299) {
                val msg = try { JSONObject(text).getJSONObject("error").getString("message") } catch (e: JSONException) { "The server answered $code." }
                throw ApiException(code, msg)
            }
            JSONTokener(text).nextValue()
        } catch (e: ApiException) {
            throw e
        } catch (e: JSONException) {
            throw ApiException(0, "That address answers, but it isn't an AppYard server.")
        } catch (e: Exception) {
            throw ApiException(0, "Can't reach the server. Is this phone on the same private network?")
        } finally {
            c.disconnect()
        }
    }

    private suspend fun obj(method: String, path: String, body: JSONObject? = null) =
        call(method, path, body) as? JSONObject ?: throw ApiException(0, "That address answers, but it isn't an AppYard server.")

    private suspend fun arr(path: String) =
        call("GET", path) as? JSONArray ?: throw ApiException(0, "That address answers, but it isn't an AppYard server.")

    /** Another server's JSON isn't a crash, just the wrong address. */
    private inline fun <T> read(f: () -> T): T = try {
        f()
    } catch (e: JSONException) {
        throw ApiException(0, "That address answers, but it isn't an AppYard server.")
    }

    /** Returns the session token and the account's email. */
    suspend fun login(email: String, password: String, device: String): Pair<String, String> {
        val r = obj("POST", "/auth/login", JSONObject().put("email", email).put("password", password).put("device", device))
        return read { r.getString("token") to r.getJSONObject("user").getString("email") }
    }

    suspend fun logout() { obj("POST", "/auth/logout", JSONObject()) }
    suspend fun apps(): List<StoreApp> { val a = arr("/apps"); return read { StoreApp.list(a) } }
    suspend fun versions(pkg: String): List<Version> { val a = arr("/apps/$pkg/versions"); return read { Version.list(a) } }
    suspend fun link(pkg: String, code: Long): Link {
        val r = obj("GET", "/apps/$pkg/versions/$code/link")
        return read { Link(server + r.getString("url"), r.getLong("size"), r.getString("sha256")) }
    }

    suspend fun reviews(pkg: String): Reviews { val o = obj("GET", "/apps/$pkg/reviews"); return read { Reviews.of(o) } }
    suspend fun review(pkg: String, stars: Int, text: String) { obj("PUT", "/apps/$pkg/review", JSONObject().put("stars", stars).put("text", text)) }
    suspend fun unreview(pkg: String) { call("DELETE", "/apps/$pkg/review") }

    fun banner(sha: String) = "$server/api/v1/banners/$sha.jpg"
    fun icon(sha: String) = "$server/api/v1/icons/$sha.png"
    fun shot(pkg: String, sha: String) = "$server/api/v1/shots/$pkg/$sha.jpg"
}
