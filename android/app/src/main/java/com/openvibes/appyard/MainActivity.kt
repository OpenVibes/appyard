package com.openvibes.appyard

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.LaunchedEffect
import com.openvibes.appyard.ui.AppYardTheme
import com.openvibes.appyard.ui.Root

class MainActivity : ComponentActivity() {
    private val model: AppModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (model.signedIn) {
            UpdateWorker.schedule(this, model.session.interval)
            if (model.apps == null) model.refresh()
        }
        take(intent)
        setContent {
            val dark = when (model.theme) { Theme.System -> isSystemInDarkTheme(); Theme.Light -> false; Theme.Dark -> true }
            LaunchedEffect(dark) {
                val bars = if (dark) SystemBarStyle.dark(0) else SystemBarStyle.light(0, 0)
                enableEdgeToEdge(bars, bars)
            }
            AppYardTheme(dark) { Root(model) }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        take(intent)
    }

    override fun onResume() {
        super.onResume()
        Installer.inFront(this)
        model.resumed()
    }

    override fun onPause() {
        Installer.inBack(this)
        super.onPause()
    }

    private fun take(i: Intent) {
        if (i.getStringExtra("open") == "updates") { model.tab = Tab.Updates; model.pages.clear(); model.refresh() }
        if (!BuildConfig.DEBUG) return
        // Layout checks: adb shell am start -n …/.MainActivity --es test_server … --es test_email … --es test_password … --es test_open apps|charts|categories|search:<words>|updates|you|check|app:<package>|category:<name>|developer:<name> --es test_theme light|dark|system
        fun go() = i.getStringExtra("test_open")?.let { where ->
            model.pages.clear()
            model.query = ""
            when {
                where == "check" -> UpdateWorker.testSoon(this)
                where.startsWith("app:") -> model.show(where.removePrefix("app:"))
                where.startsWith("category:") -> model.push(Page.Category(where.removePrefix("category:")))
                where.startsWith("developer:") -> model.push(Page.Developer(where.removePrefix("developer:")))
                where.startsWith("search") -> { model.tab = Tab.Search; model.query = where.substringAfter(':', "") }
                where == "apps" || where == "charts" || where == "categories" -> { model.tab = Tab.Apps; model.section = listOf("apps", "charts", "categories").indexOf(where) }
                else -> Tab.entries.firstOrNull { it.name.equals(where, true) }?.let { model.tab = it }
            }
        }
        i.getStringExtra("test_theme")?.let { t -> Theme.entries.firstOrNull { it.name.equals(t, true) }?.let(model::pickTheme) }
        val server = i.getStringExtra("test_server")
        if (server != null) model.signIn(server, i.getStringExtra("test_email").orEmpty(), i.getStringExtra("test_password").orEmpty()) { go() } else go()
    }
}
