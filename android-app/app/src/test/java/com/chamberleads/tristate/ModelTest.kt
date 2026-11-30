package com.chamberleads.tristate

import com.chamberleads.tristate.model.ChamberLead
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ModelTest {
    @Test
    fun socialEntriesAndHasAnySocialWorkCorrectly() {
        val emptyLead = ChamberLead(
            id = 1L,
            businessName = "Test Biz",
            state = "WV",
            county = "",
            city = "Morgantown",
            address = "",
            zipCode = "",
            phone = "",
            email = "",
            website = "",
            niche = "General Business",
            rawCategories = "",
            description = "",
            chamberName = "Morgantown Chamber",
            chamberUrl = "",
            profileUrl = "",
            facebookUrl = "",
            facebookFollowers = null,
            instagramUrl = "",
            instagramFollowers = null,
            linkedinUrl = "",
            linkedinFollowers = null,
            xUrl = "",
            xFollowers = null,
            youtubeUrl = "",
            youtubeFollowers = null,
            tiktokUrl = "",
            tiktokFollowers = null,
            totalSocialFollowers = 0,
            completenessScore = 15
        )
        assertFalse(emptyLead.hasAnySocial())
        assertEquals(0, emptyLead.socialEntries().size)

        val richLead = emptyLead.copy(
            facebookUrl = "https://facebook.com/testbiz",
            facebookFollowers = 1200,
            youtubeUrl = "https://youtube.com/@testbiz",
            youtubeFollowers = 450,
            totalSocialFollowers = 1650
        )
        assertTrue(richLead.hasAnySocial())
        assertEquals(2, richLead.socialEntries().size)
        assertEquals(1200, richLead.socialEntries()[0].followers)
        assertEquals(450, richLead.socialEntries()[1].followers)
    }
}
