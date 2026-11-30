package com.chamberleads.tristate

import android.content.Intent
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.core.content.FileProvider
import androidx.lifecycle.viewmodel.compose.viewModel
import com.chamberleads.tristate.ui.ChamberLeadsScreen
import com.chamberleads.tristate.ui.LeadViewModel
import com.chamberleads.tristate.ui.theme.ChamberLeadsTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val vm: LeadViewModel = viewModel()
            val state by vm.uiState.collectAsState()

            val dbPicker = rememberLauncherForActivityResult(
                contract = ActivityResultContracts.OpenDocument()
            ) { uri ->
                if (uri != null) vm.importDb(uri)
            }

            ChamberLeadsTheme {
                ChamberLeadsScreen(
                    uiState = state,
                    onQueryChange = vm::onQueryChange,
                    onSelectState = vm::onSelectState,
                    onSelectNiche = vm::onSelectNiche,
                    onTogglePhone = vm::togglePhoneOnly,
                    onToggleEmail = vm::toggleEmailOnly,
                    onToggleWebsite = vm::toggleWebsiteOnly,
                    onToggleSocials = vm::toggleSocialsOnly,
                    onToggleFollowers = vm::toggleFollowersOnly,
                    onCycleSort = vm::cycleSort,
                    onResetFilters = vm::resetFilters,
                    onLoadMore = vm::loadMore,
                    onSelectLead = vm::selectLead,
                    onExportCsv = {
                        vm.exportCsv { file, count ->
                            val uri = FileProvider.getUriForFile(
                                this,
                                "${packageName}.fileprovider",
                                file
                            )
                            val share = Intent(Intent.ACTION_SEND).apply {
                                type = "text/csv"
                                putExtra(Intent.EXTRA_STREAM, uri)
                                putExtra(Intent.EXTRA_SUBJECT, "Tri-State Chamber Leads ($count)")
                                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                            }
                            Toast.makeText(this, "Exported $count leads", Toast.LENGTH_SHORT).show()
                            startActivity(Intent.createChooser(share, "Share Chamber Leads CSV"))
                        }
                    },
                    onImportDb = {
                        dbPicker.launch(arrayOf("*/*"))
                    },
                    onClearMessage = vm::clearStatusMessage
                )
            }
        }
    }
}
