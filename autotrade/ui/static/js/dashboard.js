/* AutoTrade Dashboard JS */
const API_BASE = '';
let equityChart = null;
let refreshInterval = null;

// ---- Dashboard Data ----
async function refreshData() {
    try {
        const res = await fetch(`${API_BASE}/api/portfolio`);
        if (!res.ok) return;
        const data = await res.json();
        updateKPIs(data);
        updatePositions(data.portfolio?.positions || []);
        updateStatusDot(true);
        // Pass portfolio data for position count, but also fetch agent status
        updateStatusPills(data);
        const updateEl = document.getElementById('last-update');
        if (updateEl) updateEl.innerText = `Last update: ${new Date().toLocaleTimeString()}`;
    } catch(e) { updateStatusDot(false); }

    loadRecentSignals();
    loadRecentTrades();
    // Also refresh agent status for the pills
    updateStatusPills();
}

function updateKPIs(data) {
    const p = data.portfolio || {};
    const r = data.risk || {};
    setText('kpi-equity', `$${(p.equity||0).toFixed(2)}`);
    setText('kpi-balance', `$${(p.balance||0).toFixed(2)}`);

    const pnl = p.total_pnl || 0;
    setText('kpi-pnl', `$${pnl.toFixed(2)}`);
    setClass('kpi-pnl', pnl >= 0 ? 'pnl-positive' : 'pnl-negative');

    const pnlPct = p.total_pnl_pct || 0;
    const el = document.getElementById('kpi-pnl-pct');
    if (el) { el.textContent = `${pnlPct >= 0 ? '+' : ''}${pnlPct.toFixed(2)}%`; el.className = `kpi-change ${pnlPct >= 0 ? 'positive' : 'negative'}`; }

    const eqChange = document.getElementById('kpi-equity-change');
    if (eqChange) { eqChange.textContent = `${pnlPct >= 0 ? '▲' : '▼'} ${Math.abs(pnlPct).toFixed(2)}%`; eqChange.className = `kpi-change ${pnlPct >= 0 ? 'positive' : 'negative'}`; }

    setText('kpi-winrate', `${(p.win_rate||0).toFixed(1)}%`);
    setText('kpi-trades-count', `${p.total_trades||0} trades`);
    setText('kpi-open', p.open_positions || 0);
    setText('kpi-risk', `${(r.risk_pct||2.0).toFixed(1)}%`);

    const streak = r.consecutive_wins > 0 ? `🔥 ${r.consecutive_wins} wins` : r.consecutive_losses > 0 ? `❄️ ${r.consecutive_losses} losses` : '--';
    setText('kpi-streak', streak);
}

function updatePositions(positions) {
    const list = document.getElementById('positions-list');
    if (!list) return;
    if (!positions.length) { list.innerHTML = '<p class="empty-state">No open positions</p>'; return; }
    list.innerHTML = positions.map(p => `
        <div class="position-item">
            <div class="position-info">
                <span class="position-symbol">${p.symbol} <span class="badge badge-${p.direction.toLowerCase()}">${p.direction}</span></span>
                <span class="position-details">Entry: ${p.entry} | Current: ${p.current}</span>
            </div>
            <div class="position-pnl ${p.pnl >= 0 ? 'pnl-positive' : 'pnl-negative'}">
                ${p.pnl >= 0 ? '+' : ''}$${p.pnl.toFixed(2)} (${p.pnl_pct >= 0 ? '+' : ''}${p.pnl_pct.toFixed(2)}%)
            </div>
        </div>`).join('');
}

async function loadRecentSignals() {
    try {
        const res = await fetch(`${API_BASE}/api/signals`);
        const data = await res.json();
        const tbody = document.getElementById('signals-body');
        if (!tbody) return;
        const signals = data.signals || [];
        if (!signals.length) { tbody.innerHTML = '<tr><td colspan="8" class="empty-state">No signals yet</td></tr>'; return; }
        tbody.innerHTML = signals.slice(0, 8).map(s => `<tr>
            <td>${new Date(s.timestamp).toLocaleTimeString()}</td>
            <td>${s.symbol}</td>
            <td><span class="badge badge-${s.direction.toLowerCase()}">${s.direction}</span></td>
            <td>${Number(s.entry_price).toFixed(2)}</td>
            <td>${Number(s.stop_loss).toFixed(2)}</td>
            <td>${Number(s.take_profit).toFixed(2)}</td>
            <td>${s.rr_ratio}</td>
            <td>${s.source}</td>
        </tr>`).join('');
    } catch(e) {}
}

async function loadRecentTrades() {
    try {
        const res = await fetch(`${API_BASE}/api/trades`);
        const data = await res.json();
        const tbody = document.getElementById('trades-body');
        if (!tbody) return;
        const trades = data.trades || [];
        if (!trades.length) { tbody.innerHTML = '<tr><td colspan="7" class="empty-state">No trades yet</td></tr>'; return; }
        tbody.innerHTML = trades.slice(0, 8).map(t => {
            const statusClass = t.status.includes('TP') ? 'badge-tp' : t.status.includes('SL') ? 'badge-sl' : 'badge-open';
            return `<tr>
                <td>${new Date(t.entry_time).toLocaleString()}</td>
                <td>${t.symbol}</td>
                <td><span class="badge badge-${t.direction.toLowerCase()}">${t.direction}</span></td>
                <td>${Number(t.entry_price).toFixed(2)}</td>
                <td>${t.exit_price ? Number(t.exit_price).toFixed(2) : '--'}</td>
                <td class="${t.pnl >= 0 ? 'pnl-positive' : 'pnl-negative'}">${t.pnl >= 0 ? '+' : ''}$${t.pnl.toFixed(2)}</td>
                <td><span class="badge ${statusClass}">${t.status.replace('CLOSED_','')}</span></td>
            </tr>`;
        }).join('');
    } catch(e) {}
}

// ---- Trades Page ----
async function loadAllTrades() {
    try {
        const res = await fetch(`${API_BASE}/api/trades`);
        const data = await res.json();
        const tbody = document.getElementById('full-trades-body');
        if (!tbody) return;
        const trades = data.trades || [];
        if (!trades.length) { tbody.innerHTML = '<tr><td colspan="14" class="empty-state">No trades yet</td></tr>'; return; }
        tbody.innerHTML = trades.map(t => {
            const statusClass = t.status.includes('TP') ? 'badge-tp' : t.status.includes('SL') ? 'badge-sl' : 'badge-open';
            return `<tr>
                <td>${t.id}</td>
                <td>${new Date(t.entry_time).toLocaleString()}</td>
                <td>${t.symbol}</td>
                <td><span class="badge badge-${t.direction.toLowerCase()}">${t.direction}</span></td>
                <td>${Number(t.entry_price).toFixed(4)}</td>
                <td>${t.exit_price ? Number(t.exit_price).toFixed(4) : '--'}</td>
                <td>${Number(t.stop_loss).toFixed(4)}</td>
                <td>${Number(t.take_profit).toFixed(4)}</td>
                <td>${t.rr_ratio}</td>
                <td>${Number(t.position_size).toFixed(6)}</td>
                <td class="${t.pnl >= 0 ? 'pnl-positive' : 'pnl-negative'}">${t.pnl >= 0 ? '+' : ''}$${t.pnl.toFixed(2)}</td>
                <td class="${t.pnl_pct >= 0 ? 'pnl-positive' : 'pnl-negative'}">${(t.pnl_pct*100).toFixed(2)}%</td>
                <td><span class="badge ${statusClass}">${t.status.replace('CLOSED_','')}</span></td>
                <td>${t.source}</td>
            </tr>`;
        }).join('');
    } catch(e) {}
}

function exportCSV() { window.open(`${API_BASE}/api/trades?format=csv`); }

// ---- Backtest Page ----
async function loadBacktestResults() {
    try {
        const res = await fetch(`${API_BASE}/api/backtest`);
        const data = await res.json();
        const r = data.results;
        if (!r) return;
        setText('bt-total', r.total_trades);
        setText('bt-winrate', `${r.win_rate}%`);
        setText('bt-pnl', `$${r.total_pnl}`);
        setText('bt-drawdown', `$${r.max_drawdown} (${r.max_drawdown_pct}%)`);
        setText('bt-sharpe', r.sharpe_ratio);
        setText('bt-best', `$${r.best_trade}`);

        const details = document.getElementById('bt-details');
        if (details) {
            details.innerHTML = [
                ['Strategy', r.strategy], ['Period', r.period], ['Starting Capital', `$${r.starting_capital}`],
                ['Ending Capital', `$${r.ending_capital}`], ['Wins / Losses', `${r.wins} / ${r.losses}`],
                ['Avg R:R', r.avg_rr], ['Worst Trade', `$${r.worst_trade}`],
            ].map(([l,v]) => `<div class="detail-row"><span class="detail-label">${l}</span><span class="detail-value">${v}</span></div>`).join('');
        }

        // Monthly chart
        if (r.monthly_breakdown?.length) {
            const ctx = document.getElementById('monthly-chart');
            if (ctx) {
                new Chart(ctx, { type: 'bar', data: {
                    labels: r.monthly_breakdown.map(m => m.month),
                    datasets: [{ label: 'Monthly P&L ($)', data: r.monthly_breakdown.map(m => m.pnl),
                        backgroundColor: r.monthly_breakdown.map(m => m.pnl >= 0 ? 'rgba(16,185,129,0.6)' : 'rgba(239,68,68,0.6)'),
                        borderRadius: 6 }]
                }, options: { responsive: true, plugins: { legend: { display: false } },
                    scales: { y: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#94a3b8' } },
                              x: { grid: { display: false }, ticks: { color: '#94a3b8' } } } } });
            }
        }
    } catch(e) {}
}

// ---- Settings Page ----
async function loadSettings() {
    try {
        const res = await fetch(`${API_BASE}/api/settings`);
        const data = await res.json();
        const grid = document.getElementById('settings-grid');
        if (!grid) return;
        const items = [
            ['Exchange', data.exchange], ['Assets', (data.assets||[]).join(', ')],
            ['Timeframe', data.timeframe], ['Strategy', data.strategy],
            ['Starting Capital', `$${data.starting_capital}`],
            ['Risk Per Trade', `${(data.risk_per_trade*100).toFixed(1)}%`],
            ['Max Open Trades', data.max_open_trades],
            ['Daily Loss Limit', `${(data.daily_loss_limit*100)}%`],
            ['AI Brain', data.ai_brain_enabled ? '✅ Enabled' : '❌ Disabled'],
            ['LLM Provider', data.llm_provider],
        ];
        grid.innerHTML = items.map(([l,v]) => `<div class="setting-item"><span class="setting-label">${l}</span><span class="setting-value">${v}</span></div>`).join('');
    } catch(e) {}
}

async function loadAIDecisions() {
    try {
        const res = await fetch(`${API_BASE}/api/ai-decisions`);
        const data = await res.json();
        const tbody = document.getElementById('ai-body');
        if (!tbody) return;
        const decisions = data.decisions || [];
        if (!decisions.length) { tbody.innerHTML = '<tr><td colspan="6" class="empty-state">No AI decisions yet</td></tr>'; return; }
        tbody.innerHTML = decisions.slice(0, 20).map(d => `<tr>
            <td>${new Date(d.timestamp).toLocaleString()}</td>
            <td>${d.symbol}</td>
            <td><span class="badge badge-${d.direction.toLowerCase()}">${d.direction}</span></td>
            <td>${d.indicators?.rsi || '--'}</td>
            <td>${d.indicators?.macd || '--'}</td>
            <td style="max-width:200px;overflow:hidden;text-overflow:ellipsis">${d.decision_raw?.substring(0,80) || '--'}</td>
        </tr>`).join('');
    } catch(e) {}
}

// ---- Agent Status ----
async function updateStatusPills(portfolioData) {
    // Always fetch agent status for the pills
    let agentData = null;
    try {
        const res = await fetch(`${API_BASE}/api/agent-status`);
        if (res.ok) agentData = await res.json();
    } catch(e) { /* ignore */ }

    if (agentData) {
        // Update status pills in dashboard
        updatePill('pill-scheduler', agentData.scheduler_running || agentData.trader_active);
        updatePill('pill-ai', agentData.ai_brain_active);
        updatePill('pill-webhook', agentData.webhook_active);

        // Update positions pill from agent status (which includes portfolio)
        const posEl = document.getElementById('pill-positions-text');
        if (posEl && agentData.portfolio) {
            const count = agentData.portfolio.open_positions || 0;
            posEl.textContent = `${count} Position${count !== 1 ? 's' : ''}`;
        }
        const posPill = document.getElementById('pill-positions');
        if (posPill && agentData.portfolio) {
            posPill.className = `status-pill ${agentData.portfolio.open_positions > 0 ? 'active' : ''}`;
        }
    } else if (portfolioData?.portfolio) {
        // Fallback: update positions pill from portfolio data
        const count = portfolioData.portfolio.open_positions || 0;
        const posEl = document.getElementById('pill-positions-text');
        if (posEl) posEl.textContent = `${count} Position${count !== 1 ? 's' : ''}`;
    }
}

function updatePill(id, isActive) {
    const el = document.getElementById(id);
    if (!el) return;
    if (isActive) {
        el.classList.add('active');
    } else {
        el.classList.remove('active');
    }
}

// ---- Trades Page ----
async function loadAllTrades() {

// ---- Auto-refresh on dashboard ----
if (window.location.pathname === '/' || window.location.pathname === '') {
    refreshData();
    refreshInterval = setInterval(refreshData, 10000);
}
