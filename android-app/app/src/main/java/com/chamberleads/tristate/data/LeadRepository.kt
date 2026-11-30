package com.chamberleads.tristate.data

import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.net.Uri
import com.chamberleads.tristate.model.ChamberLead
import com.chamberleads.tristate.model.DashboardStats
import com.chamberleads.tristate.model.LeadFilter
import com.chamberleads.tristate.model.NicheCount
import com.chamberleads.tristate.model.SortOption
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

class LeadRepository(private val context: Context) {

    private val dbFile: File
        get() = context.getDatabasePath("chamber_leads.db")

    private var cachedDb: SQLiteDatabase? = null

    private fun ensureDatabaseOpen(): SQLiteDatabase? {
        cachedDb?.let {
            if (it.isOpen) return it
        }
        val target = dbFile
        target.parentFile?.mkdirs()

        // Copy bundled asset DB if missing or if asset length changed (new app build)
        val prefs = context.getSharedPreferences("db_meta", Context.MODE_PRIVATE)
        val assetExists = runCatching {
            context.assets.open("chamber_leads.db").use { input ->
                val expectedBytes = runCatching { context.assets.openFd("chamber_leads.db").length }.getOrDefault(-1L)
                val lastCopiedSize = prefs.getLong("asset_size", -2L)
                if (!target.exists() || target.length() == 0L || (expectedBytes > 0 && expectedBytes != lastCopiedSize)) {
                    target.outputStream().use { out -> input.copyTo(out) }
                    prefs.edit().putLong("asset_size", expectedBytes).apply()
                }
            }
            true
        }.getOrDefault(false)

        if (!assetExists && !target.exists()) {
            return null
        }

        val db = SQLiteDatabase.openDatabase(
            target.absolutePath,
            null,
            SQLiteDatabase.OPEN_READONLY
        )
        cachedDb = db
        return db
    }

    suspend fun importExternalDb(uri: Uri): Boolean = withContext(Dispatchers.IO) {
        val target = dbFile
        target.parentFile?.mkdirs()
        val temp = File(context.cacheDir, "import_temp.db")
        context.contentResolver.openInputStream(uri)?.use { input ->
            temp.outputStream().use { out -> input.copyTo(out) }
        } ?: return@withContext false

        // Validate schema has 'leads' table
        val valid = runCatching {
            SQLiteDatabase.openDatabase(temp.absolutePath, null, SQLiteDatabase.OPEN_READONLY).use { testDb ->
                testDb.rawQuery("SELECT COUNT(*) FROM leads", null).use { c ->
                    c.moveToFirst()
                }
            }
        }.getOrDefault(false)

        if (!valid) {
            temp.delete()
            return@withContext false
        }

        cachedDb?.close()
        cachedDb = null
        temp.copyTo(target, overwrite = true)
        temp.delete()
        true
    }

    suspend fun getDashboardStats(): DashboardStats = withContext(Dispatchers.IO) {
        val db = ensureDatabaseOpen() ?: return@withContext DashboardStats()
        db.rawQuery(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN state = 'WV' THEN 1 ELSE 0 END) AS wv,
                SUM(CASE WHEN state = 'PA' THEN 1 ELSE 0 END) AS pa,
                SUM(CASE WHEN state = 'OH' THEN 1 ELSE 0 END) AS oh,
                SUM(CASE WHEN phone != '' THEN 1 ELSE 0 END) AS w_phone,
                SUM(CASE WHEN email != '' THEN 1 ELSE 0 END) AS w_email,
                SUM(CASE WHEN website != '' THEN 1 ELSE 0 END) AS w_web,
                SUM(CASE WHEN facebook_url != '' OR instagram_url != '' OR linkedin_url != '' OR x_url != '' OR youtube_url != '' OR tiktok_url != '' THEN 1 ELSE 0 END) AS w_social,
                SUM(CASE WHEN total_social_followers > 0 THEN 1 ELSE 0 END) AS w_followers,
                COUNT(DISTINCT chamber_name) AS chambers
            FROM leads
            """.trimIndent(),
            null
        ).use { c ->
            if (!c.moveToFirst()) return@withContext DashboardStats()
            DashboardStats(
                total = c.getInt(0),
                wvCount = c.getInt(1),
                paCount = c.getInt(2),
                ohCount = c.getInt(3),
                withPhone = c.getInt(4),
                withEmail = c.getInt(5),
                withWebsite = c.getInt(6),
                withSocials = c.getInt(7),
                withFollowers = c.getInt(8),
                chamberCount = c.getInt(9)
            )
        }
    }

    suspend fun getNiches(state: String): List<NicheCount> = withContext(Dispatchers.IO) {
        val db = ensureDatabaseOpen() ?: return@withContext emptyList()
        val where = if (state != "ALL") "WHERE state = ?" else ""
        val args = if (state != "ALL") arrayOf(state) else emptyArray()
        val list = mutableListOf<NicheCount>()
        db.rawQuery(
            "SELECT niche, COUNT(*) AS cnt FROM leads $where GROUP BY niche ORDER BY cnt DESC LIMIT 40",
            args
        ).use { c ->
            while (c.moveToNext()) {
                list.add(NicheCount(c.getString(0) ?: "General Business", c.getInt(1)))
            }
        }
        list
    }

    private fun buildWhere(filter: LeadFilter): Pair<String, Array<String>> {
        val clauses = mutableListOf<String>()
        val args = mutableListOf<String>()

        if (filter.state != "ALL") {
            clauses.add("state = ?")
            args.add(filter.state)
        }
        if (filter.niche != "ALL") {
            clauses.add("niche = ?")
            args.add(filter.niche)
        }
        if (filter.onlyWithPhone) clauses.add("phone != ''")
        if (filter.onlyWithEmail) clauses.add("email != ''")
        if (filter.onlyWithWebsite) clauses.add("website != ''")
        if (filter.onlyWithSocials) {
            clauses.add("(facebook_url != '' OR instagram_url != '' OR linkedin_url != '' OR x_url != '' OR youtube_url != '' OR tiktok_url != '')")
        }
        if (filter.onlyWithFollowers) clauses.add("total_social_followers > 0")

        val q = filter.query.trim()
        if (q.isNotEmpty()) {
            val like = "%$q%"
            clauses.add(
                "(business_name LIKE ? OR city LIKE ? OR niche LIKE ? OR raw_categories LIKE ? OR chamber_name LIKE ? OR email LIKE ? OR phone LIKE ? OR website LIKE ?)"
            )
            repeat(8) { args.add(like) }
        }

        val whereSql = if (clauses.isEmpty()) "" else "WHERE " + clauses.joinToString(" AND ")
        return whereSql to args.toTypedArray()
    }

    suspend fun countMatching(filter: LeadFilter): Int = withContext(Dispatchers.IO) {
        val db = ensureDatabaseOpen() ?: return@withContext 0
        val (whereSql, args) = buildWhere(filter)
        db.rawQuery("SELECT COUNT(*) FROM leads $whereSql", args).use { c ->
            if (c.moveToFirst()) c.getInt(0) else 0
        }
    }

    suspend fun queryLeads(
        filter: LeadFilter,
        limit: Int = 80,
        offset: Int = 0
    ): List<ChamberLead> = withContext(Dispatchers.IO) {
        val db = ensureDatabaseOpen() ?: return@withContext emptyList()
        val (whereSql, args) = buildWhere(filter)
        val orderSql = when (filter.sort) {
            SortOption.SCORE -> "ORDER BY completeness_score DESC, total_social_followers DESC, business_name ASC"
            SortOption.FOLLOWERS -> "ORDER BY total_social_followers DESC, completeness_score DESC, business_name ASC"
            SortOption.NAME -> "ORDER BY business_name ASC"
        }
        val list = mutableListOf<ChamberLead>()
        db.rawQuery(
            "SELECT * FROM leads $whereSql $orderSql LIMIT ? OFFSET ?",
            args + arrayOf(limit.toString(), offset.toString())
        ).use { c ->
            while (c.moveToNext()) {
                list.add(readCursorRow(c))
            }
        }
        list
    }

    suspend fun exportFilteredCsv(filter: LeadFilter, outFile: File): Int = withContext(Dispatchers.IO) {
        val db = ensureDatabaseOpen() ?: return@withContext 0
        val (whereSql, args) = buildWhere(filter)
        outFile.parentFile?.mkdirs()
        var count = 0
        outFile.bufferedWriter(Charsets.UTF_8).use { writer ->
            writer.write("\uFEFF")
            writer.write(
                "Business Name,Niche,Raw Categories,State,City,Address,ZIP,Phone,Email,Website,Facebook,FB Followers,Instagram,IG Followers,LinkedIn,LI Followers,X,X Followers,YouTube,YT Followers,TikTok,TT Followers,Total Followers,Chamber\n"
            )
            db.rawQuery(
                "SELECT * FROM leads $whereSql ORDER BY state ASC, completeness_score DESC, business_name ASC",
                args
            ).use { c ->
                while (c.moveToNext()) {
                    val r = readCursorRow(c)
                    val cols = listOf(
                        r.businessName,
                        r.niche,
                        r.rawCategories,
                        r.state,
                        r.city,
                        r.address,
                        r.zipCode,
                        r.phone,
                        r.email,
                        r.website,
                        r.facebookUrl,
                        r.facebookFollowers?.toString() ?: "",
                        r.instagramUrl,
                        r.instagramFollowers?.toString() ?: "",
                        r.linkedinUrl,
                        r.linkedinFollowers?.toString() ?: "",
                        r.xUrl,
                        r.xFollowers?.toString() ?: "",
                        r.youtubeUrl,
                        r.youtubeFollowers?.toString() ?: "",
                        r.tiktokUrl,
                        r.tiktokFollowers?.toString() ?: "",
                        r.totalSocialFollowers.toString(),
                        r.chamberName
                    )
                    writer.write(cols.joinToString(",") { csvEscape(it) })
                    writer.write("\n")
                    count++
                }
            }
        }
        count
    }

    private fun csvEscape(v: String): String {
        val clean = v.replace("\r", " ").replace("\n", " ").trim()
        return if (clean.contains(',') || clean.contains('"')) {
            "\"" + clean.replace("\"", "\"\"") + "\""
        } else {
            clean
        }
    }

    private fun Cursor.optIntOrNull(idx: Int): Int? = if (isNull(idx)) null else getInt(idx)

    private fun readCursorRow(c: Cursor): ChamberLead = ChamberLead(
        id = c.getLong(c.getColumnIndexOrThrow("id")),
        businessName = c.getString(c.getColumnIndexOrThrow("business_name")) ?: "",
        state = c.getString(c.getColumnIndexOrThrow("state")) ?: "",
        county = c.getString(c.getColumnIndexOrThrow("county")) ?: "",
        city = c.getString(c.getColumnIndexOrThrow("city")) ?: "",
        address = c.getString(c.getColumnIndexOrThrow("address")) ?: "",
        zipCode = c.getString(c.getColumnIndexOrThrow("zip_code")) ?: "",
        phone = c.getString(c.getColumnIndexOrThrow("phone")) ?: "",
        email = c.getString(c.getColumnIndexOrThrow("email")) ?: "",
        website = c.getString(c.getColumnIndexOrThrow("website")) ?: "",
        niche = c.getString(c.getColumnIndexOrThrow("niche")) ?: "General Business",
        rawCategories = c.getString(c.getColumnIndexOrThrow("raw_categories")) ?: "",
        description = c.getString(c.getColumnIndexOrThrow("description")) ?: "",
        chamberName = c.getString(c.getColumnIndexOrThrow("chamber_name")) ?: "",
        chamberUrl = c.getString(c.getColumnIndexOrThrow("chamber_url")) ?: "",
        profileUrl = c.getString(c.getColumnIndexOrThrow("profile_url")) ?: "",
        facebookUrl = c.getString(c.getColumnIndexOrThrow("facebook_url")) ?: "",
        facebookFollowers = c.optIntOrNull(c.getColumnIndexOrThrow("facebook_followers")),
        instagramUrl = c.getString(c.getColumnIndexOrThrow("instagram_url")) ?: "",
        instagramFollowers = c.optIntOrNull(c.getColumnIndexOrThrow("instagram_followers")),
        linkedinUrl = c.getString(c.getColumnIndexOrThrow("linkedin_url")) ?: "",
        linkedinFollowers = c.optIntOrNull(c.getColumnIndexOrThrow("linkedin_followers")),
        xUrl = c.getString(c.getColumnIndexOrThrow("x_url")) ?: "",
        xFollowers = c.optIntOrNull(c.getColumnIndexOrThrow("x_followers")),
        youtubeUrl = c.getString(c.getColumnIndexOrThrow("youtube_url")) ?: "",
        youtubeFollowers = c.optIntOrNull(c.getColumnIndexOrThrow("youtube_followers")),
        tiktokUrl = c.getString(c.getColumnIndexOrThrow("tiktok_url")) ?: "",
        tiktokFollowers = c.optIntOrNull(c.getColumnIndexOrThrow("tiktok_followers")),
        totalSocialFollowers = c.getInt(c.getColumnIndexOrThrow("total_social_followers")),
        completenessScore = c.getInt(c.getColumnIndexOrThrow("completeness_score"))
    )
}
