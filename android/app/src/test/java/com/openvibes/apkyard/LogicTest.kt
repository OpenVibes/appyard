package com.openvibes.apkyard

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class LogicTest {
    private val keyA = "a".repeat(64)
    private val keyB = "b".repeat(64)

    private fun version(code: Long, channel: String = "stable", minSdk: Int = 29, signer: String = keyA) =
        Version(code = code, name = "$code.0", minSdk = minSdk, size = 1000, sha256 = "", notes = "", channel = channel, state = "live", created = 0.0, signer = signer)

    private fun app(stable: Long?, beta: Long? = null, minSdk: Int = 29, pkg: String = "com.example.alpha") = StoreApp(
        pkg = pkg, label = pkg, summary = "", description = "", iconSha = null, signer = keyA,
        latest = stable?.let { version(it, minSdk = minSdk) }, latestBeta = beta?.let { version(it, "beta") }, shots = emptyList(),
    )

    private fun status(a: StoreApp, i: Installed?, beta: Boolean = false, sdk: Int = 35) = statusOf(a, i, beta, sdk)

    @Test fun notInstalled() = assertEquals(Status.NotInstalled, status(app(2), null))

    @Test fun sameCodeIsUpToDate() = assertEquals(Status.UpToDate, status(app(2), Installed(2, keyA)))

    @Test fun lowerCodeHasAnUpdate() = assertEquals(Status.Update(version(2)), status(app(2), Installed(1, keyA)))

    @Test fun higherCodeIsNewer() = assertEquals(Status.Newer, status(app(2), Installed(3, keyA)))

    @Test fun anotherKeyIsSignedDifferentlyWhateverTheCode() {
        for (code in listOf(1L, 2L, 3L)) assertEquals(Status.SignedDifferently, status(app(2), Installed(code, keyB)))
    }

    @Test fun unknownKeyIsNotTreatedAsDifferent() = assertEquals(Status.Update(version(2)), status(app(2), Installed(1, null)))

    @Test fun nothingOffered() {
        assertEquals(Status.NotOffered, status(app(null), null))
        assertEquals(Status.UpToDate, status(app(null), Installed(1, keyA)))
    }

    @Test fun betaOnlyWhenWanted() {
        assertEquals(Status.UpToDate, status(app(2, beta = 3), Installed(2, keyA)))
        assertEquals(Status.Update(version(3, "beta")), status(app(2, beta = 3), Installed(2, keyA), beta = true))
        // A beta older than the stable version isn't an upgrade.
        assertEquals(Status.UpToDate, status(app(4, beta = 3), Installed(4, keyA), beta = true))
    }

    @Test fun tooNewForThisAndroid() = assertEquals(Status.NeedsAndroid(36), status(app(2, minSdk = 36), null, sdk = 35))

    @Test fun pendingUpdatesSkipsEverythingElse() {
        val apps = listOf(app(2, pkg = "a.update"), app(2, pkg = "a.same"), app(2, pkg = "a.newer"), app(2, pkg = "a.other"), app(2, pkg = "a.missing"), app(1, beta = 2, pkg = "a.beta"))
        val have = mapOf("a.update" to Installed(1, keyA), "a.same" to Installed(2, keyA), "a.newer" to Installed(3, keyA),
            "a.other" to Installed(1, keyB), "a.beta" to Installed(1, keyA))
        assertEquals(listOf("a.update"), pendingUpdates(apps, have, includeBeta = false, sdk = 35).map { it.first.pkg })
        assertEquals(listOf("a.update", "a.beta"), pendingUpdates(apps, have, includeBeta = true, sdk = 35).map { it.first.pkg })
    }

    @Test fun installingWhatNeedsAnUninstallFirst() {
        val a = app(3)
        assertEquals(false, needsUninstall(a, version(3), Installed(2, keyA)))
        assertEquals(false, needsUninstall(a, version(3), null))
        assertEquals(true, needsUninstall(a, version(1), Installed(2, keyA)))   // going back
        assertEquals(true, needsUninstall(a, version(3), Installed(2, keyB)))   // another key
        assertEquals(false, needsUninstall(a, version(2), Installed(2, keyA)))  // reinstalling the same one
    }

    @Test fun parsesTheServersAnswer() {
        val j = JSONArray("""[{"package":"com.example.alpha","label":"Alpha","summary":"Notes","description":"","icon_sha":"abc",
            "signer":"$keyA","visibility":"everyone","latest":{"code":2,"name":"2.0","min_sdk":26,"size":12774,"sha256":"f","notes":"- Hi",
            "channel":"stable","state":"live","created":1.5},"latest_beta":null,"shots":["s1"]}]""")
        val a = StoreApp.list(j).single()
        assertEquals("com.example.alpha", a.pkg)
        assertEquals(2L, a.latest!!.code)
        assertNull(a.latestBeta)
        assertEquals(listOf("s1"), a.shots)
        assertNull(StoreApp.of(JSONObject("""{"package":"x","label":"x","signer":"","latest":null,"icon_sha":null}""")).iconSha)
    }

    @Test fun serverAddressesAreTidied() {
        assertEquals("http://box:8860", tidyServer(" box:8860/ "))
        assertEquals("http://box:8860", tidyServer("http://box:8860/app/"))
        assertEquals("https://apps.example.com", tidyServer("https://apps.example.com"))
        assertEquals("http://box:8860", tidyServer("box"))
    }

    @Test fun sizesRoundLikeTheWebApp() {
        assertEquals("13 KB", bytes(12774))
        assertEquals("4.0 MB", bytes(4_049_504))
    }

    @Test fun notificationTextIsTheFirstLineWithoutMarkdown() {
        assertEquals("Tables you edit cell by cell", firstLine("- **Tables** you edit cell by cell\n- Faster search"))
        assertEquals("Fixes the build", firstLine("\n\n## Fixes `the` build\n"))
        assertEquals("See the notes", firstLine("See [the notes](https://example.com)"))
        assertEquals("", firstLine("  \n"))
    }

    @Test fun theOfferedVersionsOwnKeyCounts() {
        // Someone published version 3 with the wrong key, as a beta: people on the stable version aren't affected.
        val a = app(2).copy(signer = keyB, latestBeta = version(3, "beta", signer = keyB))
        assertEquals(Status.UpToDate, status(a, Installed(2, keyA)))
        assertEquals(Status.SignedDifferently, status(a, Installed(2, keyA), beta = true))
        assertEquals(false, needsUninstall(a, version(2), Installed(2, keyA)))
        assertEquals(true, needsUninstall(a, version(3, signer = keyB), Installed(2, keyA)))
    }

    @Test fun neverOffersToReplaceWithSomethingThisPhoneCantRun() =
        assertEquals(Status.NeedsAndroid(36), status(app(3, minSdk = 36), Installed(2, keyB), sdk = 35))

    @Test fun readsTheKeyOfEachVersion() =
        assertEquals(keyB, Version.of(JSONObject("""{"code":1,"signer":"$keyB"}""")).signer)
}
