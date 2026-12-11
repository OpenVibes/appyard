package com.openvibes.appyard

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

enum class Theme { System, Light, Dark }

/** The server, the sign-in (encrypted with a key that never leaves Android's Keystore) and the settings. */
class Session(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("appyard", Context.MODE_PRIVATE)

    var server: String
        get() = prefs.getString("server", "").orEmpty()
        set(v) = prefs.edit().putString("server", v).apply()

    var email: String
        get() = prefs.getString("email", "").orEmpty()
        set(v) = prefs.edit().putString("email", v).apply()

    var token: String?
        get() = prefs.getString("token", null)?.let(::decrypt)
        set(v) = prefs.edit().apply { if (v == null) remove("token") else putString("token", encrypt(v)) }.apply()

    var beta: Boolean
        get() = prefs.getBoolean("beta", false)
        set(v) = prefs.edit().putBoolean("beta", v).apply()

    var notify: Boolean
        get() = prefs.getBoolean("notify", true)
        set(v) = prefs.edit().putBoolean("notify", v).apply()

    var theme: Theme
        get() = Theme.entries.firstOrNull { it.name == prefs.getString("theme", null) } ?: Theme.System
        set(v) = prefs.edit().putString("theme", v.name).apply()

    /** Minutes between background checks. */
    var interval: Int
        get() = prefs.getInt("interval", 360)
        set(v) = prefs.edit().putInt("interval", v).apply()

    /** The updates last notified about, so the same ones aren't announced twice. */
    var announced: Set<String>
        get() = prefs.getStringSet("announced", emptySet()).orEmpty()
        set(v) = prefs.edit().putStringSet("announced", v).apply()

    fun api(): Api? = token?.takeIf { server.isNotEmpty() }?.let { Api(server, it) }

    fun signOut() {
        token = null
        announced = emptySet()
    }

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(
                KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256).build()
            )
            generateKey()
        }
    }

    private fun encrypt(plain: String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        return Base64.encodeToString(c.iv + c.doFinal(plain.toByteArray()), Base64.NO_WRAP)
    }

    private fun decrypt(stored: String): String? = try {
        val raw = Base64.decode(stored, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, raw, 0, 12)) }
        String(c.doFinal(raw, 12, raw.size - 12))
    } catch (e: Exception) {
        null
    }

    private companion object {
        const val ALIAS = "appyard-session"
    }
}
