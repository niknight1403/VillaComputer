package com.villacomputer.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ArrowDownward
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.villacomputer.app.model.LogEntry
import com.villacomputer.app.ui.components.CompactCard
import com.villacomputer.app.ui.components.StatusBadge
import com.villacomputer.app.ui.components.formatClockDe
import com.villacomputer.app.ui.components.statusColor
import com.villacomputer.app.ui.theme.LocalVillaColors
import kotlinx.coroutines.launch

@Composable
fun LogsScreen(
    logs: List<LogEntry>,
    sourceFilter: String?,
    onSourceFilterChange: (String?) -> Unit,
) {
    val vc = LocalVillaColors.current
    var levelFilter by remember { mutableStateOf("ALLE") }
    var searchQuery by remember { mutableStateOf("") }
    var autoScroll by remember { mutableStateOf(true) }

    // Order chronologically oldest -> newest so scrolling back up browses history naturally,
    // while newest entries sit at the bottom like a live console tail!
    val filteredLogs = remember(logs, levelFilter, sourceFilter, searchQuery) {
        logs
            .sortedBy { it.createdAt }
            .filter { entry ->
                (levelFilter == "ALLE" || entry.level.equals(levelFilter, ignoreCase = true)) &&
                    (sourceFilter.isNullOrBlank() || entry.source.contains(sourceFilter, ignoreCase = true)) &&
                    (searchQuery.isBlank() ||
                        entry.message.contains(searchQuery, ignoreCase = true) ||
                        entry.source.contains(searchQuery, ignoreCase = true))
            }
    }

    val listState = rememberLazyListState()
    val coroutineScope = rememberCoroutineScope()

    val isAtBottom by remember(filteredLogs) {
        derivedStateOf {
            val lastVisible = listState.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0
            filteredLogs.isEmpty() || lastVisible >= filteredLogs.lastIndex - 1
        }
    }

    LaunchedEffect(filteredLogs.size, filteredLogs.lastOrNull(), autoScroll) {
        if (autoScroll && filteredLogs.isNotEmpty()) {
            listState.animateScrollToItem(filteredLogs.lastIndex)
        }
    }

    val levels = listOf("ALLE", "INFO", "WARN", "ERROR", "DEBUG")

    Box(modifier = Modifier.fillMaxSize()) {
        Column(modifier = Modifier.fillMaxSize()) {
            OutlinedTextField(
                value = searchQuery,
                onValueChange = { searchQuery = it },
                placeholder = { Text("Logs durchsuchen (Node, Fehler, Route)...") },
                leadingIcon = { Icon(Icons.Rounded.Search, null) },
                trailingIcon = {
                    if (searchQuery.isNotEmpty()) {
                        IconButton(onClick = { searchQuery = "" }) {
                            Icon(Icons.Rounded.Close, "Suche löschen")
                        }
                    }
                },
                singleLine = true,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 12.dp, vertical = 6.dp),
            )

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 12.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                LazyRow(
                    modifier = Modifier.weight(1f),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    items(levels) { lvl ->
                        FilterChip(
                            selected = levelFilter == lvl,
                            onClick = { levelFilter = lvl },
                            label = { Text(lvl, fontSize = 11.sp) },
                            modifier = Modifier.height(36.dp),
                        )
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Live", fontSize = 11.sp, color = vc.mutedText)
                    Spacer(Modifier.width(4.dp))
                    Switch(
                        modifier = Modifier.semantics { contentDescription = "Neue Log-Einträge automatisch anzeigen" },
                        checked = autoScroll,
                        onCheckedChange = { autoScroll = it },
                    )
                }
            }

            if (!sourceFilter.isNullOrBlank()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    InputChip(
                        selected = true,
                        onClick = { onSourceFilterChange(null) },
                        label = { Text("Quelle: $sourceFilter", fontSize = 12.sp) },
                        trailingIcon = { Icon(Icons.Rounded.Close, null, modifier = Modifier.size(16.dp)) },
                    )
                }
            }

            LazyColumn(
                state = listState,
                modifier = Modifier.fillMaxSize().testTag("logEntries"),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                if (filteredLogs.isEmpty()) {
                    item {
                        CompactCard {
                            Text("Keine passenden Log-Einträge gefunden.", color = vc.mutedText, fontSize = 13.sp)
                        }
                    }
                } else {
                    items(filteredLogs, key = { "${it.id}-${it.createdAt}-${it.message.hashCode()}" }) { log ->
                        val lvlColor = statusColor(log.level, vc)
                        CompactCard(
                            onClick = { onSourceFilterChange(log.source) },
                            borderColor = if (log.level == "ERROR") vc.red.copy(alpha = 0.5f) else vc.border,
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                                ) {
                                    StatusBadge(log.level, lvlColor)
                                    Text(
                                        log.source,
                                        fontSize = 11.sp,
                                        fontFamily = FontFamily.Monospace,
                                        color = vc.cyan,
                                        fontWeight = FontWeight.SemiBold,
                                    )
                                }
                                Text(
                                    formatClockDe(log.createdAt),
                                    fontSize = 11.sp,
                                    fontFamily = FontFamily.Monospace,
                                    color = vc.mutedText,
                                )
                            }
                            Spacer(Modifier.height(6.dp))
                            Text(
                                log.message,
                                fontSize = 12.sp,
                                fontFamily = FontFamily.Monospace,
                                lineHeight = 17.sp,
                            )
                        }
                    }
                }
            }
        }

        if (!isAtBottom && filteredLogs.isNotEmpty()) {
            SmallFloatingActionButton(
                onClick = {
                    autoScroll = true
                    coroutineScope.launch {
                        listState.animateScrollToItem(filteredLogs.lastIndex)
                    }
                },
                containerColor = vc.cyan,
                contentColor = MaterialTheme.colorScheme.onPrimary,
                modifier = Modifier
                    .align(Alignment.BottomEnd)
                    .padding(16.dp),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(Icons.Rounded.ArrowDownward, null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(4.dp))
                    Text("Neueste", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}
