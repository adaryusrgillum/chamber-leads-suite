package com.chamberleads.tristate.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Sort
import androidx.compose.material.icons.filled.Apartment
import androidx.compose.material.icons.filled.Call
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Clear
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Email
import androidx.compose.material.icons.filled.FilterList
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.LocationOn
import androidx.compose.material.icons.filled.Public
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.UploadFile
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.chamberleads.tristate.model.ChamberLead
import com.chamberleads.tristate.model.DashboardStats
import com.chamberleads.tristate.model.LeadFilter
import com.chamberleads.tristate.model.NicheCount
import com.chamberleads.tristate.model.SortOption
import com.chamberleads.tristate.ui.theme.ChamberLeadsTheme
import java.text.NumberFormat
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChamberLeadsScreen(
    uiState: LeadsUiState,
    onQueryChange: (String) -> Unit,
    onSelectState: (String) -> Unit,
    onSelectNiche: (String) -> Unit,
    onTogglePhone: () -> Unit,
    onToggleEmail: () -> Unit,
    onToggleWebsite: () -> Unit,
    onToggleSocials: () -> Unit,
    onToggleFollowers: () -> Unit,
    onCycleSort: () -> Unit,
    onResetFilters: () -> Unit,
    onLoadMore: () -> Unit,
    onSelectLead: (ChamberLead?) -> Unit,
    onExportCsv: () -> Unit,
    onImportDb: () -> Unit,
    onClearMessage: () -> Unit
) {
    val context = LocalContext.current
    val snackbarHostState = remember { SnackbarHostState() }
    var showNicheSheet by remember { mutableStateOf(false) }

    val listState = rememberLazyListState()
    val shouldLoadMore by remember(uiState.leads.size, uiState.matchingCount, uiState.isLoadingMore) {
        derivedStateOf {
            val lastVisible = listState.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0
            uiState.leads.isNotEmpty() &&
                uiState.leads.size < uiState.matchingCount &&
                lastVisible >= uiState.leads.size - 10
        }
    }

    LaunchedEffect(shouldLoadMore) {
        if (shouldLoadMore) onLoadMore()
    }

    LaunchedEffect(uiState.statusMessage) {
        uiState.statusMessage?.let { msg ->
            snackbarHostState.showSnackbar(msg)
            onClearMessage()
        }
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(
                            text = "Tri-State Chamber Leads",
                            style = MaterialTheme.typography.titleLarge,
                            fontWeight = FontWeight.Bold
                        )
                        Text(
                            text = "WV · PA · OH (${formatInt(uiState.stats.total)} businesses)",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.background
                ),
                actions = {
                    IconButton(onClick = onImportDb) {
                        Icon(Icons.Default.UploadFile, contentDescription = "Import DB")
                    }
                    IconButton(onClick = onExportCsv) {
                        Icon(Icons.Default.Download, contentDescription = "Export CSV")
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .background(MaterialTheme.colorScheme.background)
        ) {
            StateSelectorRow(
                stats = uiState.stats,
                selectedState = uiState.filter.state,
                onSelectState = onSelectState
            )

            OutlinedTextField(
                value = uiState.filter.query,
                onValueChange = onQueryChange,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 6.dp),
                placeholder = { Text("Search business, city, niche, email, phone...") },
                leadingIcon = { Icon(Icons.Default.Search, contentDescription = null) },
                trailingIcon = {
                    if (uiState.filter.query.isNotEmpty()) {
                        IconButton(onClick = { onQueryChange("") }) {
                            Icon(Icons.Default.Clear, contentDescription = "Clear search")
                        }
                    }
                },
                singleLine = true,
                shape = RoundedCornerShape(14.dp)
            )

            FilterChipBar(
                filter = uiState.filter,
                onOpenNiches = { showNicheSheet = true },
                onCycleSort = onCycleSort,
                onTogglePhone = onTogglePhone,
                onToggleEmail = onToggleEmail,
                onToggleWebsite = onToggleWebsite,
                onToggleSocials = onToggleSocials,
                onToggleFollowers = onToggleFollowers,
                onResetFilters = onResetFilters
            )

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 4.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = "${formatInt(uiState.matchingCount)} matching leads",
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.primary,
                    fontWeight = FontWeight.SemiBold
                )
                Text(
                    text = "Emails ${formatInt(uiState.stats.withEmail)} · Socials ${formatInt(uiState.stats.withSocials)}",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }

            if (uiState.isLoading && uiState.leads.isEmpty()) {
                Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator()
                }
            } else if (uiState.leads.isEmpty()) {
                Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(
                            text = "No matching businesses found",
                            style = MaterialTheme.typography.titleMedium
                        )
                        Spacer(modifier = Modifier.height(8.dp))
                        FilledTonalButton(onClick = onResetFilters) {
                            Text("Reset Filters")
                        }
                    }
                }
            } else {
                LazyColumn(
                    state = listState,
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.fillMaxSize()
                ) {
                    items(uiState.leads, key = { it.id }) { lead ->
                        LeadCard(
                            lead = lead,
                            onClick = { onSelectLead(lead) },
                            onCall = { launchDial(context, lead.phone) },
                            onEmail = { launchEmail(context, lead.email) },
                            onWebsite = { launchUrl(context, lead.website) }
                        )
                    }
                    if (uiState.isLoadingMore) {
                        item {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(16.dp),
                                contentAlignment = Alignment.Center
                            ) {
                                CircularProgressIndicator(modifier = Modifier.size(28.dp))
                            }
                        }
                    }
                }
            }
        }
    }

    if (showNicheSheet) {
        ModalBottomSheet(onDismissRequest = { showNicheSheet = false }) {
            NichePickerSheet(
                niches = uiState.niches,
                selectedNiche = uiState.filter.niche,
                onSelect = {
                    onSelectNiche(it)
                    showNicheSheet = false
                }
            )
        }
    }

    uiState.selectedLead?.let { lead ->
        ModalBottomSheet(onDismissRequest = { onSelectLead(null) }) {
            LeadDetailSheet(
                lead = lead,
                onCall = { launchDial(context, lead.phone) },
                onEmail = { launchEmail(context, lead.email) },
                onWebsite = { launchUrl(context, lead.website) },
                onMap = { launchMaps(context, lead.address.ifBlank { "${lead.city}, ${lead.state}" }) },
                onOpenUrl = { url -> launchUrl(context, url) },
                onCopy = { label, value -> copyText(context, label, value) }
            )
        }
    }
}

@Composable
private fun StateSelectorRow(
    stats: DashboardStats,
    selectedState: String,
    onSelectState: (String) -> Unit
) {
    val items = listOf(
        Triple("ALL", "All States", stats.total),
        Triple("WV", "WV", stats.wvCount),
        Triple("PA", "PA", stats.paCount),
        Triple("OH", "OH", stats.ohCount)
    )
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .horizontalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 4.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        items.forEach { (code, label, count) ->
            val selected = selectedState == code
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = if (selected) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant,
                modifier = Modifier
                    .clip(RoundedCornerShape(14.dp))
                    .clickable { onSelectState(code) }
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    Text(
                        text = label,
                        style = MaterialTheme.typography.labelLarge,
                        fontWeight = FontWeight.Bold,
                        color = if (selected) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.onSurface
                    )
                    Text(
                        text = formatInt(count),
                        style = MaterialTheme.typography.labelMedium,
                        color = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }
        }
    }
}

@Composable
private fun FilterChipBar(
    filter: LeadFilter,
    onOpenNiches: () -> Unit,
    onCycleSort: () -> Unit,
    onTogglePhone: () -> Unit,
    onToggleEmail: () -> Unit,
    onToggleWebsite: () -> Unit,
    onToggleSocials: () -> Unit,
    onToggleFollowers: () -> Unit,
    onResetFilters: () -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .horizontalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 2.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        FilterChip(
            selected = filter.niche != "ALL",
            onClick = onOpenNiches,
            label = { Text(if (filter.niche == "ALL") "Niche: All" else filter.niche) },
            leadingIcon = { Icon(Icons.Default.FilterList, null, modifier = Modifier.size(16.dp)) }
        )
        AssistChip(
            onClick = onCycleSort,
            label = { Text("Sort: ${filter.sort.label}") },
            leadingIcon = { Icon(Icons.AutoMirrored.Filled.Sort, null, modifier = Modifier.size(16.dp)) }
        )
        FilterChip(
            selected = filter.onlyWithEmail,
            onClick = onToggleEmail,
            label = { Text("Email") },
            leadingIcon = if (filter.onlyWithEmail) ({ Icon(Icons.Default.Check, null, Modifier.size(16.dp)) }) else null
        )
        FilterChip(
            selected = filter.onlyWithPhone,
            onClick = onTogglePhone,
            label = { Text("Phone") },
            leadingIcon = if (filter.onlyWithPhone) ({ Icon(Icons.Default.Check, null, Modifier.size(16.dp)) }) else null
        )
        FilterChip(
            selected = filter.onlyWithWebsite,
            onClick = onToggleWebsite,
            label = { Text("Website") },
            leadingIcon = if (filter.onlyWithWebsite) ({ Icon(Icons.Default.Check, null, Modifier.size(16.dp)) }) else null
        )
        FilterChip(
            selected = filter.onlyWithSocials,
            onClick = onToggleSocials,
            label = { Text("Socials") },
            leadingIcon = if (filter.onlyWithSocials) ({ Icon(Icons.Default.Check, null, Modifier.size(16.dp)) }) else null
        )
        FilterChip(
            selected = filter.onlyWithFollowers,
            onClick = onToggleFollowers,
            label = { Text("Followers > 0") },
            leadingIcon = if (filter.onlyWithFollowers) ({ Icon(Icons.Default.Check, null, Modifier.size(16.dp)) }) else null
        )
        if (filter != LeadFilter()) {
            TextButton(onClick = onResetFilters) {
                Text("Reset")
            }
        }
    }
}

@Composable
private fun LeadCard(
    lead: ChamberLead,
    onClick: () -> Unit,
    onCall: () -> Unit,
    onEmail: () -> Unit,
    onWebsite: () -> Unit
) {
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp)
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.Top
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = lead.businessName,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = buildString {
                            if (lead.city.isNotBlank()) append("${lead.city}, ")
                            append(lead.state)
                            if (lead.chamberName.isNotBlank()) append(" · ${lead.chamberName}")
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
                Spacer(modifier = Modifier.width(8.dp))
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = MaterialTheme.colorScheme.secondaryContainer
                ) {
                    Text(
                        text = "${lead.completenessScore}%",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
                    )
                }
            }

            Spacer(modifier = Modifier.height(8.dp))

            Row(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.horizontalScroll(rememberScrollState())
            ) {
                Surface(
                    shape = RoundedCornerShape(8.dp),
                    color = MaterialTheme.colorScheme.primaryContainer
                ) {
                    Text(
                        text = lead.niche,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                    )
                }
                if (lead.totalSocialFollowers > 0) {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = MaterialTheme.colorScheme.surfaceVariant
                    ) {
                        Text(
                            text = "${formatCompact(lead.totalSocialFollowers)} followers",
                            style = MaterialTheme.typography.labelSmall,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.secondary,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                        )
                    }
                } else if (lead.hasAnySocial()) {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = MaterialTheme.colorScheme.surfaceVariant
                    ) {
                        Text(
                            text = "${lead.socialEntries().size} social links",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                        )
                    }
                }
            }

            if (lead.phone.isNotBlank() || lead.email.isNotBlank() || lead.website.isNotBlank()) {
                Spacer(modifier = Modifier.height(8.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    if (lead.phone.isNotBlank()) {
                        QuickPill(
                            icon = Icons.Default.Call,
                            text = lead.phone,
                            onClick = onCall
                        )
                    }
                    if (lead.email.isNotBlank()) {
                        QuickPill(
                            icon = Icons.Default.Email,
                            text = lead.email,
                            onClick = onEmail,
                            modifier = Modifier.weight(1f, fill = false)
                        )
                    }
                    if (lead.website.isNotBlank()) {
                        QuickPill(
                            icon = Icons.Default.Language,
                            text = "Site",
                            onClick = onWebsite
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun QuickPill(
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(
        shape = RoundedCornerShape(10.dp),
        color = MaterialTheme.colorScheme.surfaceVariant,
        modifier = modifier
            .clip(RoundedCornerShape(10.dp))
            .clickable(onClick = onClick)
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 9.dp, vertical = 5.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Icon(icon, contentDescription = null, modifier = Modifier.size(14.dp), tint = MaterialTheme.colorScheme.primary)
            Text(
                text = text,
                style = MaterialTheme.typography.labelSmall,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}

@Composable
private fun NichePickerSheet(
    niches: List<NicheCount>,
    selectedNiche: String,
    onSelect: (String) -> Unit
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 20.dp)
            .padding(bottom = 28.dp)
            .verticalScroll(rememberScrollState())
    ) {
        Text(
            text = "Filter by Niche",
            style = MaterialTheme.typography.titleLarge,
            fontWeight = FontWeight.Bold
        )
        Spacer(modifier = Modifier.height(12.dp))
        NicheRow(
            label = "All Niches",
            count = niches.sumOf { it.count },
            selected = selectedNiche == "ALL",
            onClick = { onSelect("ALL") }
        )
        HorizontalDivider(modifier = Modifier.padding(vertical = 4.dp))
        niches.forEach { nc ->
            NicheRow(
                label = nc.niche,
                count = nc.count,
                selected = selectedNiche == nc.niche,
                onClick = { onSelect(nc.niche) }
            )
        }
    }
}

@Composable
private fun NicheRow(label: String, count: Int, selected: Boolean, onClick: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .background(if (selected) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surface)
            .clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
            modifier = Modifier.weight(1f)
        )
        Text(
            text = formatInt(count),
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.primary
        )
    }
}

@Composable
private fun LeadDetailSheet(
    lead: ChamberLead,
    onCall: () -> Unit,
    onEmail: () -> Unit,
    onWebsite: () -> Unit,
    onMap: () -> Unit,
    onOpenUrl: (String) -> Unit,
    onCopy: (String, String) -> Unit
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp)
            .padding(bottom = 32.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Text(
            text = lead.businessName,
            style = MaterialTheme.typography.headlineSmall,
            fontWeight = FontWeight.Bold
        )
        Text(
            text = buildString {
                append(lead.niche)
                if (lead.rawCategories.isNotBlank() && lead.rawCategories != lead.niche) {
                    append(" · ${lead.rawCategories}")
                }
            },
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.primary
        )

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            if (lead.phone.isNotBlank()) {
                Button(onClick = onCall, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Default.Call, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Call")
                }
            }
            if (lead.email.isNotBlank()) {
                FilledTonalButton(onClick = onEmail, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Default.Email, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Email")
                }
            }
            if (lead.website.isNotBlank()) {
                FilledTonalButton(onClick = onWebsite, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Default.Language, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Website")
                }
            }
        }

        HorizontalDivider()

        if (lead.phone.isNotBlank()) {
            DetailCopyRow("Phone", lead.phone, Icons.Default.Call, onCall) { onCopy("Phone", lead.phone) }
        }
        if (lead.email.isNotBlank()) {
            DetailCopyRow("Email", lead.email, Icons.Default.Email, onEmail) { onCopy("Email", lead.email) }
        }
        if (lead.website.isNotBlank()) {
            DetailCopyRow("Website", lead.website, Icons.Default.Language, onWebsite) { onCopy("Website", lead.website) }
        }
        if (lead.address.isNotBlank() || lead.city.isNotBlank()) {
            val addr = lead.address.ifBlank { "${lead.city}, ${lead.state} ${lead.zipCode}".trim() }
            DetailCopyRow("Address", addr, Icons.Default.LocationOn, onMap) { onCopy("Address", addr) }
        }
        if (lead.chamberName.isNotBlank()) {
            val chUrl = lead.profileUrl.ifBlank { lead.chamberUrl }
            DetailCopyRow(
                "Chamber",
                lead.chamberName,
                Icons.Default.Apartment,
                { if (chUrl.isNotBlank()) onOpenUrl(chUrl) }
            ) { onCopy("Chamber", lead.chamberName) }
        }

        val socials = lead.socialEntries()
        if (socials.isNotEmpty()) {
            HorizontalDivider()
            Text(
                text = "Social Media & Followers",
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold
            )
            socials.forEach { s ->
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = MaterialTheme.colorScheme.surfaceVariant,
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp))
                        .clickable { onOpenUrl(s.url) }
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(s.platform, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold)
                            Text(
                                s.url,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                        Spacer(Modifier.width(8.dp))
                        Text(
                            text = s.followers?.let { "${formatCompact(it)} followers" } ?: "Open",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.SemiBold,
                            color = if (s.followers != null) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.primary
                        )
                    }
                }
            }
        }

        if (lead.description.isNotBlank()) {
            HorizontalDivider()
            Text(
                text = "About",
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold
            )
            Text(
                text = lead.description,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

@Composable
private fun DetailCopyRow(
    label: String,
    value: String,
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    onAction: () -> Unit,
    onCopy: () -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .clickable(onClick = onAction)
            .padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, style = MaterialTheme.typography.bodyMedium)
        }
        IconButton(onClick = onCopy) {
            Icon(Icons.Default.ContentCopy, contentDescription = "Copy $label", modifier = Modifier.size(18.dp))
        }
    }
}

private fun formatInt(n: Int): String = NumberFormat.getIntegerInstance(Locale.US).format(n)

private fun formatCompact(n: Int): String = when {
    n >= 1_000_000 -> String.format(Locale.US, "%.1fM", n / 1_000_000.0)
    n >= 1_000 -> String.format(Locale.US, "%.1fK", n / 1_000.0)
    else -> n.toString()
}

private fun launchDial(ctx: Context, phone: String) {
    if (phone.isBlank()) return
    ctx.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$phone")))
}

private fun launchEmail(ctx: Context, email: String) {
    if (email.isBlank()) return
    ctx.startActivity(Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:$email")))
}

private fun launchUrl(ctx: Context, url: String) {
    if (url.isBlank()) return
    val fixed = if (url.startsWith("http://") || url.startsWith("https://")) url else "https://$url"
    runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(fixed))) }
}

private fun launchMaps(ctx: Context, query: String) {
    if (query.isBlank()) return
    runCatching {
        ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=${Uri.encode(query)}")))
    }
}

private fun copyText(ctx: Context, label: String, value: String) {
    val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    cm.setPrimaryClip(ClipData.newPlainText(label, value))
    Toast.makeText(ctx, "$label copied", Toast.LENGTH_SHORT).show()
}

@Preview(showBackground = true)
@Composable
fun ChamberLeadsPreview() {
    ChamberLeadsTheme(darkTheme = true) {
        ChamberLeadsScreen(
            uiState = LeadsUiState(
                stats = DashboardStats(
                    total = 4820,
                    wvCount = 910,
                    paCount = 1840,
                    ohCount = 2070,
                    withPhone = 4300,
                    withEmail = 2650,
                    withWebsite = 4100,
                    withSocials = 2900,
                    withFollowers = 640
                ),
                niches = listOf(
                    NicheCount("Restaurants & Dining", 420),
                    NicheCount("Healthcare & Medical", 390)
                ),
                leads = listOf(
                    ChamberLead(
                        id = 1L,
                        businessName = "Mountaineer Precision HVAC",
                        state = "WV",
                        county = "Monongalia",
                        city = "Morgantown",
                        address = "100 High St, Morgantown, WV 26505",
                        zipCode = "26505",
                        phone = "(304) 555-0199",
                        email = "service@mountaineerhvac.com",
                        website = "https://mountaineerhvac.com",
                        niche = "Home Services & Contractors",
                        rawCategories = "HVAC, Contractors",
                        description = "Residential and commercial HVAC in North Central WV.",
                        chamberName = "Morgantown Area Partnership",
                        chamberUrl = "https://morgantownpartnership.com",
                        profileUrl = "",
                        facebookUrl = "https://facebook.com/mountaineerhvac",
                        facebookFollowers = 2400,
                        instagramUrl = "https://instagram.com/mountaineerhvac",
                        instagramFollowers = 1150,
                        linkedinUrl = "",
                        linkedinFollowers = null,
                        xUrl = "",
                        xFollowers = null,
                        youtubeUrl = "https://youtube.com/@mountaineerhvac",
                        youtubeFollowers = 890,
                        tiktokUrl = "",
                        tiktokFollowers = null,
                        totalSocialFollowers = 4440,
                        completenessScore = 100
                    )
                ),
                matchingCount = 4820,
                isLoading = false
            ),
            onQueryChange = {},
            onSelectState = {},
            onSelectNiche = {},
            onTogglePhone = {},
            onToggleEmail = {},
            onToggleWebsite = {},
            onToggleSocials = {},
            onToggleFollowers = {},
            onCycleSort = {},
            onResetFilters = {},
            onLoadMore = {},
            onSelectLead = {},
            onExportCsv = {},
            onImportDb = {},
            onClearMessage = {}
        )
    }
}
