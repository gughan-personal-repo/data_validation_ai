/**
 * Data Validation Dashboard - Frontend JavaScript
 */

// State management
const state = {
    tables: [],
    currentFilter: 'all',
    selectedTable: null,
    loading: false,
};

// API helpers
const api = {
    async get(endpoint) {
        const response = await fetch(endpoint);
        if (!response.ok) {
            const error = await response.json().catch(() => ({ detail: response.statusText }));
            throw new Error(error.detail || 'API request failed');
        }
        return response.json();
    },
};

// DOM helpers
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => document.querySelectorAll(selector);

// Initialize on page load
document.addEventListener('DOMContentLoaded', () => {
    init();
});

async function init() {
    await Promise.all([
        loadTables(),
        loadStats(),
    ]);
}

async function refreshData() {
    await init();
    if (state.selectedTable) {
        await loadTableResult(state.selectedTable);
    } else if (state.currentFilter !== 'all') {
        await loadResultsList(state.currentFilter);
    }
}

// Load tables list
async function loadTables() {
    const tablesList = $('#tables-list');

    try {
        const data = await api.get('/api/tables');
        state.tables = data.tables || [];

        if (state.tables.length === 0) {
            tablesList.innerHTML = `
                <li class="nav-item">
                    <span class="loading-text">No tables found</span>
                </li>
            `;
            return;
        }

        tablesList.innerHTML = state.tables.map(table => `
            <li class="nav-item" data-table="${escapeHtml(table)}" onclick="selectTable('${escapeHtml(table)}')">
                <span class="nav-icon">📋</span>
                <span class="table-name" title="${escapeHtml(table)}">${getTableShortName(table)}</span>
            </li>
        `).join('');
    } catch (error) {
        console.error('Failed to load tables:', error);
        tablesList.innerHTML = `
            <li class="nav-item">
                <span class="loading-text">Error loading tables</span>
            </li>
        `;
    }
}

// Load summary stats
async function loadStats() {
    try {
        const data = await api.get('/api/stats');
        const stats = data.stats || {};

        $('#stat-tables').textContent = stats.total_tables || 0;
        $('#stat-passed').textContent = stats.passed_count || 0;
        $('#stat-failed').textContent = stats.failed_count || 0;
    } catch (error) {
        console.error('Failed to load stats:', error);
    }
}

// Filter tables in sidebar
function filterTables() {
    const query = $('#table-search').value.toLowerCase();

    $$('.tables-list .nav-item').forEach(item => {
        const table = item.dataset.table || '';
        item.style.display = table.toLowerCase().includes(query) ? '' : 'none';
    });
}

// Set quick filter
function setFilter(filter) {
    state.currentFilter = filter;
    state.selectedTable = null;

    // Update active state in nav
    $$('.nav-item[data-filter]').forEach(item => {
        item.classList.toggle('active', item.dataset.filter === filter);
    });

    $$('.tables-list .nav-item').forEach(item => {
        item.classList.remove('active');
    });

    if (filter === 'all') {
        showWelcome();
    } else {
        loadResultsList(filter);
    }
}

// Select a table
async function selectTable(tableName) {
    state.selectedTable = tableName;
    state.currentFilter = null;

    // Update active state
    $$('.nav-item[data-filter]').forEach(item => {
        item.classList.remove('active');
    });

    $$('.tables-list .nav-item').forEach(item => {
        item.classList.toggle('active', item.dataset.table === tableName);
    });

    await loadTableResult(tableName);
}

// Load single table result
async function loadTableResult(tableName) {
    showLoading();

    try {
        const data = await api.get(`/api/results/latest/${encodeURIComponent(tableName)}`);
        const result = data.result;

        showResultDetail(result);
    } catch (error) {
        console.error('Failed to load result:', error);
        showError(error.message);
    }
}

// Load results list
async function loadResultsList(status) {
    showLoading();

    try {
        const endpoint = status ? `/api/results?status=${status}&limit=50` : '/api/results?limit=50';
        const data = await api.get(endpoint);
        const results = data.results || [];

        showResultsList(results, status);
    } catch (error) {
        console.error('Failed to load results:', error);
        showError(error.message);
    }
}

// Show result detail view
function showResultDetail(result) {
    hideAllViews();

    const view = $('#result-detail');
    view.style.display = 'block';
    $('#results-view').style.display = 'block';

    // Header
    $('#result-table-name').textContent = result.table || '-';
    $('#result-layer').textContent = result.layer || '-';

    // Status badge
    const statusBadge = $('#result-status');
    const status = result.status || 'unknown';
    statusBadge.className = `status-badge ${status}`;
    statusBadge.querySelector('.status-icon').textContent = getStatusEmoji(status);
    statusBadge.querySelector('.status-text').textContent = status.toUpperCase();

    // Stats
    $('#result-executed').textContent = result.rules_executed || 0;
    $('#result-passed').textContent = result.rules_passed || 0;
    $('#result-failed').textContent = result.rules_failed || 0;
    $('#result-rate').textContent = `${(result.pass_rate || 0).toFixed(1)}%`;

    // Details
    $('#result-run-id').textContent = result.run_id ? result.run_id.substring(0, 8) + '...' : '-';
    $('#result-run-id').title = result.run_id || '';
    $('#result-started').textContent = result.started_at ? formatDate(result.started_at) : '-';
    $('#result-duration').textContent = result.duration_seconds ? `${result.duration_seconds.toFixed(2)}s` : '-';
    $('#result-cost').textContent = result.estimated_cost_usd ? `$${result.estimated_cost_usd.toFixed(4)}` : '-';

    // Progress bar
    const passRate = result.pass_rate || 0;
    const progressFill = $('#progress-fill');
    progressFill.style.width = `${passRate}%`;
    progressFill.className = 'progress-fill ' + getProgressClass(passRate);
    $('#progress-text').textContent = `${passRate.toFixed(1)}%`;

    // Violations
    const violations = result.violations || [];
    const violationsCard = $('#violations-card');

    if (violations.length > 0) {
        violationsCard.style.display = 'block';
        $('#violation-count').textContent = violations.length;
        $('#violations-list').innerHTML = violations.map(v => `
            <div class="violation-item ${v.severity?.toLowerCase() || 'medium'}">
                <div class="violation-header">
                    <span class="violation-rule">${escapeHtml(v.rule_id || 'Unknown Rule')}</span>
                    <span class="violation-severity ${v.severity?.toLowerCase() || 'medium'}">${escapeHtml(v.severity || 'medium')}</span>
                </div>
                <div class="violation-message">${escapeHtml(v.message || 'No message provided')}</div>
            </div>
        `).join('');
    } else {
        violationsCard.style.display = 'none';
    }
}

// Show results list view
function showResultsList(results, status) {
    hideAllViews();

    const view = $('#results-list-view');
    view.style.display = 'block';
    $('#results-view').style.display = 'block';

    const titleMap = {
        'all': 'All Results',
        'failed': 'Recent Failures',
        'warning': 'Warnings',
        'passed': 'Passed Validations',
    };

    $('#list-title').textContent = titleMap[status] || 'Results';

    const tbody = $('#results-table-body');

    if (results.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="6" style="text-align: center; padding: 40px; color: var(--text-muted);">
                    No results found
                </td>
            </tr>
        `;
        return;
    }

    tbody.innerHTML = results.map(r => `
        <tr onclick="selectTable('${escapeHtml(r.table)}')">
            <td><span class="status-dot ${r.status}"></span></td>
            <td>${escapeHtml(getTableShortName(r.table))}</td>
            <td>${escapeHtml(r.layer || '-')}</td>
            <td>${(r.pass_rate || 0).toFixed(1)}%</td>
            <td>${r.violation_count || 0}</td>
            <td>${r.started_at ? formatDate(r.started_at) : '-'}</td>
        </tr>
    `).join('');
}

// View state helpers
function hideAllViews() {
    $('#welcome-state').style.display = 'none';
    $('#results-view').style.display = 'none';
    $('#result-detail').style.display = 'none';
    $('#results-list-view').style.display = 'none';
    $('#loading-state').style.display = 'none';
    $('#error-state').style.display = 'none';
}

function showWelcome() {
    hideAllViews();
    $('#welcome-state').style.display = 'flex';
}

function showLoading() {
    hideAllViews();
    $('#loading-state').style.display = 'flex';
}

function showError(message) {
    hideAllViews();
    $('#error-message').textContent = message || 'An error occurred';
    $('#error-state').style.display = 'flex';
}

// Utility functions
function escapeHtml(text) {
    if (typeof text !== 'string') return text;
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function getTableShortName(fullName) {
    if (!fullName) return '-';
    const parts = fullName.split('.');
    return parts.length > 2 ? parts.slice(-2).join('.') : fullName;
}

function getStatusEmoji(status) {
    const emojis = {
        'passed': '✅',
        'failed': '❌',
        'warning': '⚠️',
        'skipped': '⏭️',
        'error': '💥',
    };
    return emojis[status] || '❓';
}

function getProgressClass(rate) {
    if (rate >= 90) return 'success';
    if (rate >= 70) return 'warning';
    return 'danger';
}

function formatDate(isoString) {
    if (!isoString) return '-';
    const date = new Date(isoString);
    return date.toLocaleString('en-US', {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
    });
}
