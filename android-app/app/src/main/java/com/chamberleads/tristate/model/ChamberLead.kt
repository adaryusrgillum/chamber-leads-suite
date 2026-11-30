package com.chamberleads.tristate.model

data class ChamberLead(
    val id: Long,
    val businessName: String,
    val state: String,
    val county: String,
    val city: String,
    val address: String,
    val zipCode: String,
    val phone: String,
    val email: String,
    val website: String,
    val niche: String,
    val rawCategories: String,
    val description: String,
    val chamberName: String,
    val chamberUrl: String,
    val profileUrl: String,
    val facebookUrl: String,
    val facebookFollowers: Int?,
    val instagramUrl: String,
    val instagramFollowers: Int?,
    val linkedinUrl: String,
    val linkedinFollowers: Int?,
    val xUrl: String,
    val xFollowers: Int?,
    val youtubeUrl: String,
    val youtubeFollowers: Int?,
    val tiktokUrl: String,
    val tiktokFollowers: Int?,
    val totalSocialFollowers: Int,
    val completenessScore: Int
) {
    fun hasAnySocial(): Boolean =
        facebookUrl.isNotBlank() ||
            instagramUrl.isNotBlank() ||
            linkedinUrl.isNotBlank() ||
            xUrl.isNotBlank() ||
            youtubeUrl.isNotBlank() ||
            tiktokUrl.isNotBlank()

    fun socialEntries(): List<SocialEntry> = buildList {
        if (facebookUrl.isNotBlank()) add(SocialEntry("Facebook", facebookUrl, facebookFollowers))
        if (instagramUrl.isNotBlank()) add(SocialEntry("Instagram", instagramUrl, instagramFollowers))
        if (linkedinUrl.isNotBlank()) add(SocialEntry("LinkedIn", linkedinUrl, linkedinFollowers))
        if (xUrl.isNotBlank()) add(SocialEntry("X", xUrl, xFollowers))
        if (youtubeUrl.isNotBlank()) add(SocialEntry("YouTube", youtubeUrl, youtubeFollowers))
        if (tiktokUrl.isNotBlank()) add(SocialEntry("TikTok", tiktokUrl, tiktokFollowers))
    }
}

data class SocialEntry(
    val platform: String,
    val url: String,
    val followers: Int?
)

data class NicheCount(
    val niche: String,
    val count: Int
)

data class DashboardStats(
    val total: Int = 0,
    val wvCount: Int = 0,
    val paCount: Int = 0,
    val ohCount: Int = 0,
    val withPhone: Int = 0,
    val withEmail: Int = 0,
    val withWebsite: Int = 0,
    val withSocials: Int = 0,
    val withFollowers: Int = 0,
    val chamberCount: Int = 0
)

enum class SortOption(val label: String) {
    SCORE("Best Data"),
    FOLLOWERS("Top Followers"),
    NAME("Name A-Z")
}

data class LeadFilter(
    val query: String = "",
    val state: String = "ALL",
    val niche: String = "ALL",
    val onlyWithPhone: Boolean = false,
    val onlyWithEmail: Boolean = false,
    val onlyWithWebsite: Boolean = false,
    val onlyWithSocials: Boolean = false,
    val onlyWithFollowers: Boolean = false,
    val sort: SortOption = SortOption.SCORE
)
