package com.openvibes.appyard

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import com.openvibes.appyard.ui.AppYardTheme
import com.openvibes.appyard.ui.Root

class MainActivity : ComponentActivity() {
    private val model: AppModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(0), SystemBarStyle.dark(0))
        if (model.signedIn) {
            UpdateWorker.schedule(this, model.session.interval)
            if (model.apps == null) model.refresh()
        }
        take(intent)
        setContent { AppYardTheme { Root(model) } }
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
        if (i.getStringExtra("open") == "updates") { model.tab = Tab.Updates; model.open = null; model.refresh() }
        if (!BuildConfig.DEBUG) return
        // Layout checks: adb shell am start -n …/.MainActivity --es test_server … --es test_email … --es test_password … --es test_open store|updates|settings|check|app:<package>
        fun go() = i.getStringExtra("test_open")?.let { where ->
            model.open = null
            when {
                where == "check" -> UpdateWorker.testSoon(this)
                where.startsWith("app:") -> model.show(where.removePrefix("app:"))
                else -> Tab.entries.firstOrNull { it.name.equals(where, true) }?.let { model.tab = it }
            }
        }
        val server = i.getStringExtra("test_server")
        if (server != null) model.signIn(server, i.getStringExtra("test_email").orEmpty(), i.getStringExtra("test_password").orEmpty()) { go() } else go()
    }
}
