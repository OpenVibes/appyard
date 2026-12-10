package com.openvibes.apkyard

import android.content.Context
import android.content.pm.PackageManager
import java.security.MessageDigest

object InstalledApps {
    fun read(context: Context, packages: Collection<String>): Map<String, Installed> {
        val pm = context.packageManager
        return packages.mapNotNull { pkg ->
            try {
                val info = pm.getPackageInfo(pkg, PackageManager.GET_SIGNING_CERTIFICATES)
                val cert = info.signingInfo?.apkContentsSigners?.firstOrNull()?.toByteArray()
                val signer = cert?.let { MessageDigest.getInstance("SHA-256").digest(it).joinToString("") { b -> "%02x".format(b) } }
                pkg to Installed(info.longVersionCode, signer)
            } catch (e: PackageManager.NameNotFoundException) {
                null
            }
        }.toMap()
    }
}
