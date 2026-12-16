package com.jarvis.interfaceapp.avatar.pandore

import android.content.Context
import com.jarvis.interfaceapp.avatar.assets.readBounded
import com.jarvis.interfaceapp.avatar.assets.ResourceLimit
import android.util.AtomicFile
import com.jarvis.interfaceapp.avatar.v2.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.io.InputStream

/**
 * Private, bounded V2 store. One decoded pack per Application; no URI or network access retained.
 * GENESIS 1.2: Pandore is the former Athena. The bundled pack and the imported active pack are looked up under the
 * new name first, then under the LEGACY name; a legacy active pack is copied to the new place once, and the old
 * file is kept untouched as the backup.
 */
class PandoreResources(private val context:Context,private val bundled:()->InputStream={openBundled(context)}) {
    companion object {
        const val BUNDLED="pandore-private/pandore-review.zip"
        const val LEGACY_BUNDLED="athena-private/athena-review.zip"   // LEGACY
        const val ACTIVE="pandore/active-v2.zip"
        const val LEGACY_ACTIVE="athena/active-v2.zip"                // LEGACY
        fun openBundled(context:Context):InputStream=try {context.assets.open(BUNDLED)} catch(_:java.io.IOException) {context.assets.open(LEGACY_BUNDLED)}
    }
    private val mutex=Mutex()
    private val active=AtomicFile(File(context.filesDir,ACTIVE))
    private fun migrateLegacyActive() {
        val legacy=File(context.filesDir,LEGACY_ACTIVE)
        if(active.baseFile.exists() || !legacy.isFile) return
        val bytes=legacy.inputStream().use {it.readBounded(ResourceLimit.BUNDLE_BYTES)}
        active.baseFile.parentFile?.mkdirs()
        val output=active.startWrite()
        try {output.write(bytes);active.finishWrite(output)}catch(e:Exception){active.failWrite(output);throw e}
    }
    private var cached:LoadedPremiumPack?=null
    suspend fun load():LoadedPremiumPack?=withContext(Dispatchers.IO) {mutex.withLock {
        cached?.let {return@withLock it}
        runCatching {migrateLegacyActive()}   // a failed copy leaves the legacy file in place; it is never deleted
        val candidates=listOf<()->InputStream>({active.openRead()},bundled)
        for(open in candidates) {
            try { return@withLock decode(open()).also {cached=it} }
            catch(e:kotlinx.coroutines.CancellationException) {throw e}
            catch(_:Exception) { /* Preserve invalid source; try only the next premium source. */ }
        }
        null
    }}
    suspend fun importPack(input:InputStream):LoadedPremiumPack=withContext(Dispatchers.IO) {mutex.withLock {
        val bytes=input.use {it.readBounded(ResourceLimit.BUNDLE_BYTES)}
        val pack=decode(bytes.inputStream())
        active.baseFile.parentFile?.mkdirs()
        val output=active.startWrite()
        try {output.write(bytes);active.finishWrite(output)}catch(e:Exception){active.failWrite(output);throw e}
        cached=pack;pack
    }}
    private fun decode(input:InputStream):LoadedPremiumPack {
        val validated=PremiumPackLoader.validate(PremiumZipSource(input))
        require(validated.manifest.artGrade==ArtGrade.PREMIUM_CANDIDATE) {"DEMONSTRATION_NOT_PRIMARY"}
        require(validated.manifest.resolve(PremiumKey())!=null) {"NEUTRAL_REQUIRED"}
        return PremiumPackLoader.decode(validated)
    }
}
