import tempfile, os, sys, json
sys.path.insert(0, os.path.abspath("backend"))
from app.options.paper_trading.paper_engine import PaperTradingEngine

tmp_dir = tempfile.mkdtemp()
storage_path = os.path.join(tmp_dir, 'test_paper.json')
engine = PaperTradingEngine(storage_path=storage_path)
engine.configure_session_cutoff(enabled=False)
engine.state['balance'] = 100000.0
engine._save_state()

print("Initial Balance:", engine.state['balance'])

# Open
open_res = engine.open_position(
    instrument='NIFTY 50',
    contract_symbol='NIFTY29DEC2625450PE',
    bias='PE',
    strike=25450.0,
    expiry='29DEC2026',
    entry_premium=80.0,
    position_type='BUY',
    lots=2,
    lot_size=65,
    stop_loss=60.0,
    target_1=100.0,
    target_2=120.0,
    market_features={'allowAfterHoursSimulation': True, 'isTradeQualified': True, 'dataStatus': 'VERIFIED_LIVE'},
)
pos = open_res['position']
print("After Open Balance:", engine.state['balance'])
print("Position marginUsed:", pos.get('marginUsed'))

# Partial Exit
pe_res = engine.execute_partial_exit(
    position_id=pos['id'],
    exit_lots=1,
    exit_price=100.0,
    exit_label='TARGET_1',
)
print("After Partial Exit Balance:", engine.state['balance'])
print("Partial record:", json.dumps(pe_res['partialRecord'], indent=2))

# Close
close_res = engine.close_position(
    position_id=pos['id'],
    exit_price=115.0,
    exit_reason='Target 2 Hit',
)
print("After Close Balance:", engine.state['balance'])
print("Total Realized Gross PnL:", engine.state.get('totalRealizedGrossPnl'))
print("Total Realized Net PnL:", engine.state.get('totalRealizedNetPnl'))
print("Total Trading Costs:", engine.state.get('totalTradingCosts'))
print("Closed Trade summary:")
t = close_res['trade']
print(f"  entryPremium: {t.get('entryPremium')}")
print(f"  exitPremium: {t.get('exitPremium')}")
print(f"  weightedExitPremium: {t.get('weightedExitPremium')}")
print(f"  grossPnl: {t.get('grossPnl')}")
print(f"  netPnl: {t.get('netPnl')}")
print(f"  totalCosts: {t.get('totalCosts')}")
print(f"  partialExits: {len(t.get('partialExits', []))}")
