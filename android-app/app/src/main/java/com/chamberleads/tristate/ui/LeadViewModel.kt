package com.chamberleads.tristate.ui

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.chamberleads.tristate.data.LeadRepository
import com.chamberleads.tristate.model.ChamberLead
import com.chamberleads.tristate.model.DashboardStats
import com.chamberleads.tristate.model.LeadFilter
import com.chamberleads.tristate.model.NicheCount
import com.chamberleads.tristate.model.SortOption
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.File

data class LeadsUiState(
    val stats: DashboardStats = DashboardStats(),
    val filter: LeadFilter = LeadFilter(),
    val niches: List<NicheCount> = emptyList(),
    val leads: List<ChamberLead> = emptyList(),
    val matchingCount: Int = 0,
    val isLoading: Boolean = true,
    val isLoadingMore: Boolean = false,
    val selectedLead: ChamberLead? = null,
    val statusMessage: String? = null
)

class LeadViewModel(application: Application) : AndroidViewModel(application) {
    private val repo = LeadRepository(application.applicationContext)

    private val _uiState = MutableStateFlow(LeadsUiState())
    val uiState: StateFlow<LeadsUiState> = _uiState.asStateFlow()

    private var searchJob: Job? = null
    private val pageSize = 80

    init {
        refreshAll()
    }

    fun refreshAll() {
        viewModelScope.launch {
            _uiState.update { it.copy(isLoading = true) }
            val stats = repo.getDashboardStats()
            val filter = _uiState.value.filter
            val niches = repo.getNiches(filter.state)
            val totalMatch = repo.countMatching(filter)
            val rows = repo.queryLeads(filter, limit = pageSize, offset = 0)
            _uiState.update {
                it.copy(
                    stats = stats,
                    niches = niches,
                    matchingCount = totalMatch,
                    leads = rows,
                    isLoading = false
                )
            }
        }
    }

    fun onQueryChange(q: String) {
        _uiState.update { it.copy(filter = it.filter.copy(query = q)) }
        searchJob?.cancel()
        searchJob = viewModelScope.launch {
            delay(220)
            reloadLeads()
        }
    }

    fun onSelectState(state: String) {
        _uiState.update {
            it.copy(filter = it.filter.copy(state = state, niche = "ALL"))
        }
        viewModelScope.launch {
            val niches = repo.getNiches(state)
            _uiState.update { it.copy(niches = niches) }
            reloadLeads()
        }
    }

    fun onSelectNiche(niche: String) {
        _uiState.update { it.copy(filter = it.filter.copy(niche = niche)) }
        viewModelScope.launch { reloadLeads() }
    }

    fun togglePhoneOnly() {
        _uiState.update { it.copy(filter = it.filter.copy(onlyWithPhone = !it.filter.onlyWithPhone)) }
        viewModelScope.launch { reloadLeads() }
    }

    fun toggleEmailOnly() {
        _uiState.update { it.copy(filter = it.filter.copy(onlyWithEmail = !it.filter.onlyWithEmail)) }
        viewModelScope.launch { reloadLeads() }
    }

    fun toggleWebsiteOnly() {
        _uiState.update { it.copy(filter = it.filter.copy(onlyWithWebsite = !it.filter.onlyWithWebsite)) }
        viewModelScope.launch { reloadLeads() }
    }

    fun toggleSocialsOnly() {
        _uiState.update { it.copy(filter = it.filter.copy(onlyWithSocials = !it.filter.onlyWithSocials)) }
        viewModelScope.launch { reloadLeads() }
    }

    fun toggleFollowersOnly() {
        _uiState.update { it.copy(filter = it.filter.copy(onlyWithFollowers = !it.filter.onlyWithFollowers)) }
        viewModelScope.launch { reloadLeads() }
    }

    fun cycleSort() {
        val next = when (_uiState.value.filter.sort) {
            SortOption.SCORE -> SortOption.FOLLOWERS
            SortOption.FOLLOWERS -> SortOption.NAME
            SortOption.NAME -> SortOption.SCORE
        }
        _uiState.update { it.copy(filter = it.filter.copy(sort = next)) }
        viewModelScope.launch { reloadLeads() }
    }

    fun resetFilters() {
        _uiState.update { it.copy(filter = LeadFilter()) }
        viewModelScope.launch {
            val niches = repo.getNiches("ALL")
            _uiState.update { it.copy(niches = niches) }
            reloadLeads()
        }
    }

    private suspend fun reloadLeads() {
        _uiState.update { it.copy(isLoading = true) }
        val filter = _uiState.value.filter
        val total = repo.countMatching(filter)
        val rows = repo.queryLeads(filter, limit = pageSize, offset = 0)
        _uiState.update {
            it.copy(
                matchingCount = total,
                leads = rows,
                isLoading = false
            )
        }
    }

    fun loadMore() {
        val cur = _uiState.value
        if (cur.isLoadingMore || cur.leads.size >= cur.matchingCount) return
        viewModelScope.launch {
            _uiState.update { it.copy(isLoadingMore = true) }
            val extra = repo.queryLeads(cur.filter, limit = pageSize, offset = cur.leads.size)
            _uiState.update {
                it.copy(
                    leads = it.leads + extra,
                    isLoadingMore = false
                )
            }
        }
    }

    fun selectLead(lead: ChamberLead?) {
        _uiState.update { it.copy(selectedLead = lead) }
    }

    fun exportCsv(onReady: (File, Int) -> Unit) {
        viewModelScope.launch {
            val outFile = File(
                getApplication<Application>().cacheDir,
                "exports/chamber_leads_${_uiState.value.filter.state.lowercase()}.csv"
            )
            val cnt = repo.exportFilteredCsv(_uiState.value.filter, outFile)
            onReady(outFile, cnt)
        }
    }

    fun importDb(uri: Uri) {
        viewModelScope.launch {
            val ok = repo.importExternalDb(uri)
            _uiState.update {
                it.copy(
                    statusMessage = if (ok) "Imported updated lead database!" else "Invalid database file (expected 'leads' table)."
                )
            }
            if (ok) refreshAll()
        }
    }

    fun clearStatusMessage() {
        _uiState.update { it.copy(statusMessage = null) }
    }
}
