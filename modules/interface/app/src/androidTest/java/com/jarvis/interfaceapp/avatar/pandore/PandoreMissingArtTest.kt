package com.jarvis.interfaceapp.avatar.pandore

import android.content.ContextWrapper
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import com.jarvis.interfaceapp.ui.JarvisTheme
import org.junit.Rule
import org.junit.Test
import java.io.File

class PandoreMissingArtTest {
    @get:Rule val compose=createAndroidComposeRule<ComponentActivity>()
    @Test fun absentPremiumNeverDisplaysProceduralDemoAsMain() {
        val context=object:ContextWrapper(compose.activity) {override fun getFilesDir()=File(super.getFilesDir(),"pandore-empty-test")}
        context.filesDir.deleteRecursively()
        val repo=PandoreResources(context) {throw java.io.FileNotFoundException()}
        compose.setContent {JarvisTheme {PandoreAvatar(resources=repo)}}
        compose.waitUntil(10000) {compose.onAllNodesWithTag("pandore-unavailable").fetchSemanticsNodes().isNotEmpty()}
        compose.onNodeWithTag("avatar-renderer").assertDoesNotExist()
        compose.onNodeWithTag("pandore-import").assertExists()
        compose.onNodeWithTag("pandore-technical-fallback").assertDoesNotExist()
    }
}
