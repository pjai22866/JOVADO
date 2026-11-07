from datetime import UTC,datetime,timedelta
from decimal import Decimal as D
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.domains.research_v2.contracts import CanonicalCandle,CandleState,MarketTimeframe
from app.domains.research_v2.strategy_registry import StrategyDirection,StrategyPricePlan
from app.domains.research_v2.execution_replay import ReleasedReplayPlan,ReplayAssumptions,ReplayState,replay_plan

START=datetime(2026,1,5,4,tzinfo=UTC)
def bar(i,op=100,hi=102,lo=98):
    start=START+timedelta(hours=i)
    return CanonicalCandle(candle_id=f'b{i}',timeframe=MarketTimeframe.HOURLY,state=CandleState.CONFIRMED,
        start_at=start,end_at=start+timedelta(hours=1),observed_at=start+timedelta(hours=1),trading_date=start.date(),
        open=D(str(op)),high=D(str(hi)),low=D(str(lo)),close=D(str(op)),volume=100,completion_ratio=D(1))

def release(short=False,**assumptions):
    return ReleasedReplayPlan(plan_id='test-plan',symbol='TCS',timeframe=MarketTimeframe.HOURLY,family='TEST',
        direction=StrategyDirection.SHORT if short else StrategyDirection.LONG,
        released_at=START+timedelta(hours=1),signal_confirmed_at=START+timedelta(hours=1),anchor_candle_id='b0',snapshot_id='fixture',
        plan=StrategyPricePlan(entry_price=D(100),buffered_stop_price=D(106 if short else 94),target_price=D(90 if short else 110)),
        assumptions=ReplayAssumptions(**assumptions))


def test_release_never_gets_fill_from_past_or_partly_elapsed_bar():
    r=release().model_copy(update={'released_at':START+timedelta(hours=1,minutes=5)})
    assert replay_plan(r,(bar(0),bar(1))).state==ReplayState.WAITING
    out=replay_plan(r,(bar(0),bar(1),bar(2)))
    assert out.entry_at==bar(2).start_at
    assert out.actual_fill_verified is False


@pytest.mark.parametrize('short',[False,True])
def test_target_limit_and_known_cost_math(short):
    bars=(bar(1),bar(2,100,111,99) if not short else bar(2,100,101,89))
    r=replay_plan(release(short,slippage_bps=D(10),all_in_cost_bps=D(5)),bars)
    expected_entry=D('99.9' if short else '100.1');target=D(90 if short else 110)
    assert r.state==ReplayState.TARGET
    assert r.entry_price==expected_entry and r.exit_price==target
    assert r.gross_per_share==D('9.9')
    assert r.assumed_cost_per_share==(expected_entry+target)*D('.0005')
    assert r.net_per_share==r.gross_per_share-r.assumed_cost_per_share


@pytest.mark.parametrize('short',[False,True])
def test_later_gap_stop_uses_adverse_open_before_intrabar_target(short):
    later=bar(2,108,112,89) if short else bar(2,92,111,90)
    r=replay_plan(release(short,slippage_bps=D(10)),(bar(1),later))
    assert r.state==ReplayState.STOP
    assert r.exit_price==D(108 if short else 92)*(D('1.001') if short else D('.999'))
    assert r.net_per_share is None


@pytest.mark.parametrize('short,opening',[(False,93),(False,112),(True,108),(True,88)])
def test_gap_past_saved_bracket_cancels_entry(short,opening):
    r=replay_plan(release(short),(bar(1,opening,opening+1,opening-1),))
    assert r.state==ReplayState.CANCELLED
    assert r.entry_price is None and r.gross_per_share is None


def test_same_bar_both_sides_never_assumes_profitable_order():
    out=replay_plan(release(),(bar(1,100,111,93),))
    assert out.state==ReplayState.AMBIGUOUS
    assert out.exit_price is None and out.net_per_share is None


def test_unknown_cost_is_not_zero_and_no_realised_pnl_while_open():
    out=replay_plan(release(),(bar(1),))
    assert out.state==ReplayState.OPEN
    assert out.gross_per_share is None and out.assumed_cost_per_share is None


def test_invalid_history_is_withheld():
    for bars in [(bar(2),bar(1)),(bar(1).model_copy(update={'state':CandleState.DEVELOPING}),),
                 (bar(1).model_copy(update={'timeframe':MarketTimeframe.DAILY}),)]:
        assert replay_plan(release(),bars).state==ReplayState.INVALID


def test_release_rejects_neutral_wrong_geometry_and_backdated_availability():
    raw=release().model_dump(mode='json')
    for change in [{'direction':'NEUTRAL'}, {'direction':'SHORT'}, {'released_at':START.isoformat()}]:
        with pytest.raises(ValueError): ReleasedReplayPlan.model_validate({**raw,**change})


def test_offline_api_uses_identical_model_without_orders():
    r=release(all_in_cost_bps=D(5));bars=(bar(1),bar(2,100,111,99))
    response=TestClient(app).post('/api/v1/research-v2/execution-replay',json={'release':r.model_dump(mode='json'),'candles':[b.model_dump(mode='json') for b in bars]})
    assert response.status_code==200
    assert response.json()==replay_plan(r,bars).model_dump(mode='json')
    assert response.json()['actual_fill_verified'] is False


def test_missing_intraday_bar_does_not_silently_jump_to_profitable_exit():
    out=replay_plan(release(),(bar(1),bar(3,100,111,99)))
    assert out.state==ReplayState.INVALID
    assert out.net_per_share is None


def test_gap_can_destroy_minimum_reward_risk_without_crossing_stop_or_target():
    r=replay_plan(release(minimum_entry_reward_to_risk=D('1.5')),(bar(1,102,103,101),))
    assert r.state==ReplayState.CANCELLED
    assert r.entry_price is None
    assert r.entry_reward_to_risk==D(1)
