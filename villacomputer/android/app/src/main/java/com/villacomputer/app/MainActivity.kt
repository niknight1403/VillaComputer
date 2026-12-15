package com.villacomputer.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.villacomputer.app.ui.PrimaryTab
import com.villacomputer.app.ui.SubModule
import com.villacomputer.app.ui.VillaViewModel
import com.villacomputer.app.ui.components.AlertsBottomSheet
import com.villacomputer.app.ui.components.OfflineSyncBanner
import com.villacomputer.app.ui.components.VcMonogramBadge
import com.villacomputer.app.ui.screens.*
import com.villacomputer.app.ui.theme.LocalVillaColors
import com.villacomputer.app.ui.theme.VillaComputerTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val vm: VillaViewModel = viewModel()
            val ui by vm.uiState.collectAsState()

            VillaComputerTheme(darkTheme = ui.settings.darkTheme) {
                VillaComputerAppRoot(vm = vm, ui = ui)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun VillaComputerAppRoot(
    vm: VillaViewModel,
    ui: com.villacomputer.app.ui.VillaUiState,
) {
    val vc = LocalVillaColors.current
    val snackbarHostState = remember { SnackbarHostState() }

    LaunchedEffect(ui.bannerMessage) {
        val msg = ui.bannerMessage
        if (!msg.isNullOrBlank()) {
            snackbarHostState.showSnackbar(msg, duration = SnackbarDuration.Short)
            vm.dismissBanner()
        }
    }

    if (ui.activeSubModule != null) {
        BackHandler { vm.closeSubModule() }
    } else if (ui.selectedTab != PrimaryTab.DASHBOARD) {
        BackHandler { vm.selectTab(PrimaryTab.DASHBOARD) }
    }

    val openAlertsCount = ui.state.alerts.count { it.acknowledged == 0 }

    Scaffold(
        modifier = Modifier.fillMaxSize(),
        containerColor = vc.oledBackground,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = vc.graphiteSurface,
                    titleContentColor = MaterialTheme.colorScheme.onSurface,
                ),
                navigationIcon = {
                    if (ui.activeSubModule != null) {
                        IconButton(onClick = { vm.closeSubModule() }) {
                            Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = "Zurück")
                        }
                    } else {
                        Box(modifier = Modifier.padding(start = 12.dp, end = 4.dp)) {
                            VcMonogramBadge(size = 32.dp)
                        }
                    }
                },
                title = {
                    Column {
                        Text(
                            text = ui.activeSubModule?.title ?: "VillaComputer",
                            fontWeight = FontWeight.Bold,
                            fontSize = 17.sp,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(
                            text = ui.activeSubModule?.subtitle ?: if (ui.isOnline) "Live · VillaCompute Konsole" else "Offline-Cache · Bereit",
                            fontSize = 11.sp,
                            color = if (ui.isOnline) vc.green else vc.amber,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                },
                actions = {
                    IconButton(onClick = { vm.refreshNow() }) {
                        if (ui.isRefreshing) {
                            CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp, color = vc.cyan)
                        } else {
                            Icon(Icons.Rounded.Refresh, contentDescription = "Aktualisieren", tint = vc.cyan)
                        }
                    }
                    IconButton(onClick = { vm.setShowAlertsSheet(true) }) {
                        BadgedBox(
                            badge = {
                                if (openAlertsCount > 0) {
                                    Badge(containerColor = vc.red) {
                                        Text("$openAlertsCount", fontSize = 10.sp)
                                    }
                                }
                            },
                        ) {
                            Icon(Icons.Rounded.Notifications, contentDescription = "Alarmierungen")
                        }
                    }
                    IconButton(onClick = { vm.openSubModule(SubModule.SETTINGS) }) {
                        Icon(Icons.Rounded.Settings, contentDescription = "Einstellungen")
                    }
                },
            )
        },
        bottomBar = {
            NavigationBar(
                containerColor = vc.graphiteSurface,
                tonalElevation = 0.dp,
            ) {
                val navItems = listOf(
                    Triple(PrimaryTab.DASHBOARD, Icons.Rounded.Dashboard, "Übersicht"),
                    Triple(PrimaryTab.NODES, Icons.Rounded.Dns, "Nodes"),
                    Triple(PrimaryTab.JOBS, Icons.Rounded.WorkHistory, "Jobs"),
                    Triple(PrimaryTab.LOGS, Icons.Rounded.Terminal, "Logs"),
                    Triple(PrimaryTab.MORE, Icons.Rounded.Widgets, "Mehr"),
                )
                navItems.forEach { (tab, icon, label) ->
                    NavigationBarItem(
                        selected = ui.selectedTab == tab,
                        onClick = { vm.selectTab(tab) },
                        icon = { Icon(icon, contentDescription = label) },
                        label = { Text(label, fontSize = 11.sp, maxLines = 1) },
                        colors = NavigationBarItemDefaults.colors(
                            selectedIconColor = vc.cyan,
                            selectedTextColor = vc.cyan,
                            indicatorColor = vc.cyan.copy(alpha = 0.14f),
                        ),
                    )
                }
            }
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding),
        ) {
            OfflineSyncBanner(
                isOnline = ui.isOnline,
                pendingCount = ui.pendingSyncItems.size,
                syncing = ui.isSyncingQueue,
                onSyncClick = { vm.flushSyncQueue() },
            )

            Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                when (val sub = ui.activeSubModule) {
                    SubModule.TOPOLOGY -> TopologyScreen(
                        nodes = ui.state.nodes,
                        links = ui.state.topologyLinks,
                    )
                    SubModule.CASCADE -> CascadeScreen(
                        providers = ui.state.cascadeProviders,
                        rules = ui.state.routingRules,
                        cascadeTrace = ui.cascadeTrace,
                        onDismissTrace = { vm.dismissCascadeTrace() },
                        onTestCascade = { vm.testCascade() },
                        onUpdateProvider = { id, en, pr, mod -> vm.updateCascadeProvider(id, en, pr, mod) },
                        onToggleRule = { rid, en -> vm.toggleRoutingRule(rid, en) },
                    )
                    SubModule.RUNNERS -> RunnersScreen(
                        runners = ui.state.ephemeralRunners,
                        onRegisterRunner = { plat, name, gpu, mins -> vm.registerRunner(plat, name, gpu, mins) },
                        onHeartbeat = { rid, act -> vm.sendRunnerHeartbeat(rid, act) },
                    )
                    SubModule.TUNNELS -> TunnelsScreen(
                        tunnels = ui.state.tunnels,
                        onTunnelAction = { tid, act -> vm.tunnelAction(tid, act) },
                    )
                    SubModule.CHECKPOINTS -> CheckpointsScreen(
                        checkpoints = ui.state.checkpoints,
                        evaluations = ui.state.evaluations,
                        runners = ui.state.ephemeralRunners,
                        onHandoffCheckpoint = { cid, target -> vm.handoffCheckpoint(cid, target) },
                    )
                    SubModule.AUTOPILOT -> AutopilotScreen(vm = vm, ui = ui)
                    SubModule.SETTINGS -> SettingsScreen(
                        ui = ui,
                        onUpdateSettings = { fn -> vm.updateSettings(fn) },
                        onTestHealth = vm::testBackendHealth,
                        onFlushSync = { vm.flushSyncQueue() },
                        onLogin = { u, p, code -> vm.login(u, p, code) },
                        onLogout = { vm.logout() },
                    )
                    null -> when (ui.selectedTab) {
                        PrimaryTab.DASHBOARD -> DashboardScreen(
                            onDiagnostics = vm::queueDiagnostics,
                            onIntake = vm::setIntake,
                            onAccess = vm::changeWorkerAccess,
                            ui = ui,
                            onNavigateTab = { vm.selectTab(it) },
                            onOpenSubModule = { vm.openSubModule(it) },
                            onJobAction = { jid, act -> vm.performJobAction(jid, act) },
                            onOpenAlerts = { vm.setShowAlertsSheet(true) },
                            onRefresh = { vm.refreshNow() },
                        )
                        PrimaryTab.NODES -> NodesScreen(
                            nodes = ui.state.nodes,
                            onNodeAction = { nid, act -> vm.performNodeAction(nid, act) },
                            onViewLogs = { nid -> vm.openLogsForNode(nid) },
                        )
                        PrimaryTab.JOBS -> JobsScreen(
                            jobs = ui.state.jobs,
                            nodes = ui.state.nodes,
                            onJobAction = { jid, act -> vm.performJobAction(jid, act) },
                            onCreateJob = { t, jt, p, nid, r, ck -> vm.createJob(t, jt, p, nid, r, ck) },
                            onHandoffCheckpoint = { cid, target -> vm.handoffCheckpoint(cid, target) },
                        )
                        PrimaryTab.LOGS -> LogsScreen(
                            logs = ui.state.logs,
                            sourceFilter = ui.logSourceFilter,
                            onSourceFilterChange = { vm.setLogSourceFilter(it) },
                        )
                        PrimaryTab.MORE -> MoreHubScreen(
                            ui = ui,
                            onOpenSubModule = { vm.openSubModule(it) },
                        )
                    }
                }
            }
        }
    }

    if (ui.showAlertsSheet) {
        AlertsBottomSheet(
            alerts = ui.state.alerts,
            onAcknowledge = { aid -> vm.acknowledgeAlert(alertId = aid) },
            onAcknowledgeAll = { vm.acknowledgeAlert(ackAll = true) },
            onDismiss = { vm.setShowAlertsSheet(false) },
        )
    }
}
